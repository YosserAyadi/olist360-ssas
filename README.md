# Olist 360 — solution BI de bout en bout, avec un gardien qualité par IA

Projet de Business Intelligence sur les données e-commerce réelles d'**Olist** (Brésil, 2016–2018, environ 100 000 commandes) :
entrepôt de données en constellation, ETL SSIS, cube **SSAS MOLAP**, rapport **Power BI**, suivi en temps réel sous
**Elasticsearch / Kibana**, et une règle de qualité **apprise par Machine Learning (R8)** qui met en quarantaine,
avec une explication, les commandes atypiques avant leur chargement dans l'entrepôt.

> Projet réalisé en équipe à l'ISIMS (Institut Supérieur d'Informatique et de Multimédia de Sfax), matière Business Intelligence,
> par **Ridha WANNESSI**, **Yosser AYADI** et **Aymen KLAI** — encadrement : Faiza Ghozzi.
> Dépôt d'origine : [ridhaw/olist360-ssas](https://github.com/ridhaw/olist360-ssas). Rapport complet : [`docs/Rapport_Olist360.pdf`](docs/Rapport_Olist360.pdf).

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        S1[S1 · historique Olist<br/>9 CSV Kaggle]
        S2[S2 · commandes simulées<br/>JSON en continu]
        S3[S3 · API taux de change]
        S4[S4 · API météo]
    end
    S1 --> DB[Databricks<br/>Bronze → Silver → Gold]
    DB --> STG
    S2 --> L[Listener Python<br/>watchdog]
    L --> STG[(SQL Server<br/>staging)]
    S3 & S4 --> P[Planificateur<br/>APScheduler] --> STG
    STG --> V[SSIS · règles R1–R7<br/>rejets tracés]
    V --> R8{{Gardien IA · R8<br/>Isolation Forest + SHAP}}
    R8 -- commande atypique --> Q[(Quarantaine<br/>décision d'un analyste)]
    Q -- jugée NORMALE --> DW
    R8 -- commande normale --> DW[(Entrepôt dw<br/>constellation, SCD2)]
    DW --> CUBE[Cube SSAS MOLAP<br/>MDX]
    CUBE --> PBI[Power BI<br/>Q1–Q7]
    DW --> PBQ[Power BI<br/>Qualité des données]
    L --> ES[(Elasticsearch)] --> K[Kibana<br/>suivi en direct + Qualité IA]
    Q -. décisions .-> ML[Ré-entraînement<br/>MLflow]
    ML -. nouvelle version .-> R8
```

## Résultats clés

| | |
|---|---|
| **Entrepôt** | constellation de Kimball : 3 tables de faits, 7 dimensions conformes (SCD2 sur le client, dimension junk), 112 101 lignes de ventes |
| **Fiabilité de l'ETL** | contrôle de bouclage *lues = chargées + rejetées + doublons + quarantaine* vérifié sur **100 %** des lots ; rejeu d'un lot sans doublon |
| **Rapprochement** | CSV source = entrepôt = cube **au centime près** (CA 13 494 400,74 BRL) |
| **Cube MOLAP** | 3 groupes de mesures, 6 partitions, 6 agrégations ; requêtes MDX Q1–Q7 en 4 à 70 ms |
| **Gardien IA (R8)** | erreurs injectées dans le flux temps réel (passant toutes les règles R1–R7) : **97 % détectées** (29/30), 0 fausse alerte sur 480 commandes saines ; environ 1 % de fausses alertes sur 19 000 commandes historiques |
| **Boucle humaine** | ré-entraînement à partir des décisions des analystes, suivi dans MLflow : sur le même échantillon test, détection du cas le plus difficile (prix ×100 recopié dans le paiement) de 81 % à 92 % |

Les chiffres du gardien IA sont détaillés, avec leurs limites (échantillons, variabilité selon le tirage), dans [`ml/README.md`](ml/README.md).

## Aperçu

| Power BI sur le cube (Q1 — ventes) | Kibana — qualité IA en temps réel | MLflow — versions du modèle |
|---|---|---|
| ![Power BI](docs/figures/powerbi_q1.png) | ![Kibana](docs/captures_mlflow/kibana_qualite_r8.jpg) | ![MLflow](docs/captures_mlflow/mlflow_3_run_v2_apercu.jpg) |

## Technologies

SQL Server 2025 · SSIS · SSAS multidimensionnel (MOLAP, MDX) · Power BI · Databricks (PySpark) · Python
(pandas, pyodbc, watchdog, APScheduler) · Elasticsearch / Kibana 8.15 · Docker · scikit-learn (Isolation Forest) · SHAP · MLflow

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `sql/` | base `Olist360DW` (staging, entrepôt, suivi ETL), référentiels, procédures ETL (R1–R7, chargement, bouclage), vues du cube, quarantaine R8 |
| `databricks/` | notebooks Bronze → Silver → Gold et profilage de la qualité |
| `ssis/` | génération des paquets SSIS (`generer_paquets.ps1`) et paquets `.dtsx` |
| `ssas/` | construction et traitement du cube, requêtes MDX |
| `scripts/` | listener, planificateur, API, simulateur, gardien IA (`gardien_ia.py`), validation |
| `ml/` | notebook d'entraînement, ré-entraînement, évaluation dans le flux, suivi MLflow, modèles |
| `elastic/` | Docker Compose, tableaux de bord Kibana (suivi en direct Q8, qualité IA R8) |
| `powerbi/` | rapports Power BI : Q1–Q7 sur le cube, qualité des données (import SQL) |
| `docs/` | rapport PDF, figures, résultats de chaque étape, captures |

## Installation (Windows)

**Prérequis :** SQL Server 2025 Developer (instance `SQL2025`, moteur + SSIS) et une instance SSAS **multidimensionnelle**
`SQL2025MD` (`scripts/install_ssas_md.ps1`), SQL Server Management Studio 22, pilote ODBC 18, Docker Desktop, Power BI Desktop,
**Python 3.13** (un seul interpréteur pour tout le projet).

```
py -3.13 -m pip install -r requirements.txt
```

**Données :** les CSV ne sont pas dans le dépôt (121 Mo). Télécharger le jeu Kaggle « Brazilian E-Commerce Public Dataset by Olist »
et placer les 9 fichiers dans `data/raw/` ; `data/export/` est produit par Databricks.

## Lancer

```
sqlcmd -S .\SQL2025 -E -f 65001 -i sql\01_base.sql      (puis 02, 03, 04, 05)
powershell -File ssis\generer_paquets.ps1 ; DTExec /F ssis\Master.dtsx
powershell -File ssas\construire_cube.ps1 -Traiter ; powershell -File ssas\requetes_mdx.ps1
jupyter notebook ml\01_gardien_ia_extraction_entrainement.ipynb      (entraîne le gardien R8 sur l'entrepôt)
docker compose -f elastic\docker-compose.yml up -d
python elastic\creer_dashboard.py ; python elastic\creer_dashboard_qualite.py
python scripts\listener.py   |   python scripts\planificateur.py   |   python scripts\simulateur.py [--taux-r8 0.05]
python powerbi\generer_pbip.py ; python powerbi\generer_pbip_qualite.py   puis ouvrir les .pbip dans Power BI Desktop
python scripts\validation.py                               (rapprochement CSV = entrepôt = cube, rejeu)
```

Le détail de chaque étape et de ses résultats est dans [`docs/resultats_etapes.md`](docs/resultats_etapes.md).

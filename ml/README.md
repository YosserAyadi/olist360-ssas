# R8 · Gardien qualité IA

Règle de qualité **apprise** qui complète les règles R1 à R7 de `etl.p_valider` : elle repère les commandes qui passent
toutes les règles mais ne ressemblent à rien de connu dans l'historique (prix ×100, frais de port aberrants, paiement
incohérent avec les ventes, délai impossible pour la distance), les **met en quarantaine** avec une explication,
et un analyste décide ensuite de les libérer ou de les écarter.

```
stg.lignes_brut ─► etl.p_valider (R1–R7) ─► gardien_ia.py scorer (R8) ─► dimensions ─► faits ─► cube
                                                  │
                                                  └─► etl.quarantaine (+ lignes, paiements, avis) ─► Kibana (regle = R8)
                                                          │ decider NORMALE / ERREUR
                                                          └─► liberer : rechargement dans l'entrepôt
```

## Étape 1 : entraînement (`01_gardien_ia_extraction_entrainement.ipynb`)

- **Données** : l'entrepôt `dw` (lots historiques S1). Si SQL Server n'est pas joignable, le notebook recalcule les mêmes tables à partir de `data/export/*.csv`.
- **13 variables au grain commande**, en deux familles : *montants* (prix comparé à sa catégorie, frais de port, ratio payé / attendu…) et *logistique* (délais, distance, vitesse).
- **Modèle** : un Isolation Forest par famille, plus une **enveloppe apprise** (minimum et maximum de chaque variable dans l'historique). Seuil de quarantaine : 1 % des commandes.
- **Explication** : SHAP, traduit en phrase française (champ `motif` de `etl.quarantaine`).
- **Évaluation** : injection d'erreurs qui passent R1–R7, dans 500 commandes test jamais vues (`sorties/evaluation_injection.csv`).

## Étape 2 : quarantaine dans le flux ETL

| Élément | Rôle |
|---|---|
| `sql/05_quarantaine.sql` | tables `etl.quarantaine`, `etl.quarantaine_lignes / _paiements / _avis` ; procédures `p_preparer_quarantaine`, `p_mettre_en_quarantaine`, `p_decider_quarantaine`, `p_liberer_quarantaine` |
| `sql/03_procedures.sql` | `p_fin_lot` : lues = chargées + rejetées + doublons + **quarantaine** |
| `scripts/gardien_ia.py` | `scorer <batch_id>` · `liste [--toutes]` · `decider <order_id> NORMALE\|ERREUR` · `liberer` (modèle actif : `modeles/actif.txt`) |
| `ssis/generer_paquets.ps1` | le lot S2 est scindé : `Incremental_validation.dtsx` (début, R1–R7) puis `Incremental.dtsx` (dimensions, faits, bouclage, cube) |
| `scripts/listener.py` | enchaîne validation → `gardien_ia.py scorer` → chargement ; envoie les quarantaines dans Kibana (`olist-rejets-live`, `regle = R8`) |

Une commande non livrée n'est jugée que sur la famille *montants* ; une commande sans paiement dans le lot n'est pas jugée.
Si le modèle est absent, le lot est chargé sans contrôle R8 (message dans la sortie du paquet).

```
sqlcmd -S .\SQL2025 -E -f 65001 -i sql\05_quarantaine.sql
sqlcmd -S .\SQL2025 -E -f 65001 -i sql\03_procedures.sql
powershell -File ssis\generer_paquets.ps1
python scripts\listener.py            (et python scripts\simulateur.py dans une autre fenêtre)
python scripts\gardien_ia.py liste
python scripts\gardien_ia.py decider <order_id> NORMALE
python scripts\gardien_ia.py liberer
```

## Étape 3 : évaluation dans le flux, ré-entraînement avec les décisions, MLflow

| Élément | Rôle |
|---|---|
| `scripts/simulateur.py --taux-r8 0.05` | injecte des erreurs qui passent R1–R7 (prix ×100 ou ÷100, frais de port ×15, paiement ×3, livraison le jour même à plus de 1 000 km) ; vérité terrain dans `data/verite_r8.csv` |
| `etl.r8_lots` (sql/05) | par lot : commandes jugées, mises en quarantaine, version du modèle |
| `ml/evaluer_flux.py` | détection par type d'erreur et fausses alertes **dans le flux temps réel** → `sorties/evaluation_flux.csv` |
| `ml/reentrainer.py` | nouvelle version entraînée sur l'entrepôt **et les décisions des analystes**, comparée au modèle actif sur les mêmes erreurs, promue si elle fait au moins aussi bien (`modeles/actif.txt`) |
| `ml/suivi_mlflow.py` | chaque version et chaque évaluation dans MLflow (`ml/mlflow.db`, expérience `olist360-r8`) |

**Ce que le ré-entraînement fait des décisions :**
- **NORMALE** : la commande rejoint l'apprentissage (répliquée 20 fois) et élargit l'enveloppe ; surtout, la **mémoire des décisions** fait qu'une commande très proche (écart moyen ≤ 0,5 MAD sur l'ensemble de ses variables) n'est plus mise en quarantaine ;
- **ERREUR** : exclue de l'apprentissage ; une commande très proche est mise en quarantaine même sous le seuil (motif « [mémoire] … jugée ERREUR par un analyste »).

**Critères de promotion** : fausses alertes ≤ max(1,5 %, actif + 0,2 pt) et détection moyenne ≥ actif − 2 pts (`--forcer`, `--sans-promotion`).

```
pip install mlflow
python scripts\simulateur.py --taux-r8 0.05 --fichiers 40 --cadence 15     (listener lancé)
python ml\evaluer_flux.py
python scripts\gardien_ia.py decider <order_id> NORMALE|ERREUR            (quelques décisions)
python ml\reentrainer.py
mlflow ui --backend-store-uri sqlite:///ml/mlflow.db                       → http://127.0.0.1:5000
```

## Étape 4 : restitution de la qualité des données

| Élément | Rôle |
|---|---|
| `scripts/qualite_es.py` | publie la quarantaine (score, famille, motif, décision) et les statistiques par lot dans `olist-r8-quarantaines` et `olist-r8-lots` ; appelé par le listener après chaque lot et par `gardien_ia.py` après une décision |
| `elastic/creer_dashboard_qualite.py` | resynchronise tout depuis SQL Server et crée le tableau de bord Kibana **« Olist 360 — Qualité IA (R8) »** |
| `powerbi/generer_pbip_qualite.py` | rapport Power BI **Olist360_Qualite.pbip** en mode import (etl.r8_lots, etl.quarantaine, etl.journal_lots, etl.rejets) : pages « Qualité IA (R8) » et « Contrôles ETL (R1-R8) » |

```
python elastic\creer_dashboard_qualite.py      → http://localhost:5601/app/dashboards#/view/dash-olist-r8
python powerbi\generer_pbip_qualite.py          → ouvrir powerbi\Olist360_Qualite.pbip, puis Actualiser
```

# Olist 360 — résultat de chaque étape (7 décembre 2026)

| # | Étape du document | Réalisé | Résultat obtenu |
|---|---|---|---|
| 0 | Prérequis | ✅ | Instance SSAS **Multidimensionnelle** `localhost\SQL2025MD` ajoutée (code 0, mode vérifié) ; Power BI Desktop, paquets Python, module SqlServer, images Elastic installés |
| 1 | Thématique, Q1–Q8, matrice des besoins | ✅ | Partie 1 du rapport |
| 2 | S3 API taux de change | ✅ | 3 750 jours (2 628 publiés, 1 122 reportés : dernier taux connu) → `stg.taux_change` |
| 2 | S4 API météo | ✅ | 23 004 valeurs État×jour (27 capitales) + 216 récentes → `stg.meteo` |
| 2 | S2 simulateur | ✅ | JSON toutes les 10–20 s, anomalies R1/R4/R5/R6/R7 injectées |
| 2 | Profilage qualité (Databricks) | ✅ | Tous les problèmes du tableau mesurés (ex. 789 review_id répétés, 610 produits sans catégorie, 23 995 préfixes sans zéro) |
| 3.1 | Bus Kimball | ✅ | Dimensions conformes partagées par les 3 data marts |
| 3.2 | Cycle de vie | ✅ | Tableau de correspondance étape ↔ réalisation |
| 3.3.1 | User-driven + constellation | ✅ | 3 faits, 7 dimensions (D_Client SCD2 et Profil_Livraison ajoutées, justifiées) |
| 3.3.1 | Data-driven (« à faire ») | ✅ | Diagramme de classes global par rétro-ingénierie (figure 4) |
| 3.3.2 | MOLAP + estimation (« figure à ajouter ») | ✅ | Cube A densité mesurée 23,6 % ; cube B ≈ 1,8 × 10⁻¹¹ ; taille réelle 23,1 Mo (figure 5) |
| 3.3.3 | Physique | ✅ | Base Olist360DW (stg/dw/etl/cube), cube Olist360, index Elasticsearch |
| 4 | Databricks Bronze → Silver → Gold | ✅ | Job `olist_ssas_historique` (4 tâches) OK, 4 CSV exportés |
| 4 | SSIS | ✅ | 4 paquets ; `Master.dtsx` DTSER_SUCCESS en 53 s ; 112 101 F_Ventes, 97 811 F_Livraison, 103 886 F_Paiement |
| 4 | Cube SSAS | ✅ | 7 dimensions, 3 groupes de mesures, 6 partitions, 6 agrégations ; MDX Q1–Q7 en 4–70 ms |
| 4 | Listener + APScheduler | ✅ | 46 lots S2 traités (7–13 s chacun) ; APIs rafraîchies, `Referentiels.dtsx` code 0 |
| 4.4 | Rejouabilité, rejets | ✅ | Rejeu sans doublon ; bouclage lues = chargées + rejetées + doublons OK sur tous les lots |
| 4.5 | Difficultés (« à faire ») | ✅ | 10 difficultés et solutions réelles |
| 5 | Kibana Q8 | ✅ | Tableau de bord importé, rafraîchi 5 s, capture `figures/kibana_q8.png` |
| 5 | Power BI Q1–Q7 | ✅ | Projet `powerbi/Olist360.pbip` (généré par `powerbi/generer_pbip.py`) : 7 pages, connexion directe au cube `localhost\SQL2025MD`, ouvert dans Power BI Desktop et exporté en `powerbi/Olist360_PowerBI.pdf` ; une capture par question insérée en partie 5 du rapport |
| 5 | Validation | ✅ | CSV = ED = cube au centime (CA 13 494 400,74 BRL ; paiements 16 008 872,12 BRL) |
| — | Rapport | ✅ | `docs/Rapport_Olist360.pdf` (LaTeX, 20 pages) |
| R8 | Gardien qualité IA : entraînement | ✅ | Isolation Forest par famille + enveloppe apprise, explication SHAP ; erreurs injectées passant R1–R7 détectées à 100 % (prix ×100 / ÷100, paiement incohérent, délai impossible), environ 1 % de fausses alertes (`ml/`) |
| R8 | Quarantaine dans l'ETL | ✅ | validation R1–R7 → gardien → chargement ; bouclage lues = chargées + rejetées + doublons + quarantaine vérifié ; décision et libération testées |
| R8 | Évaluation dans le flux, ré-entraînement, MLflow | ✅ | 29/30 erreurs injectées détectées en temps réel, 0 fausse alerte sur 480 commandes ; v2 entraînée avec les décisions des analystes et promue |
| R8 | Restitution | ✅ | tableau de bord Kibana « Qualité IA (R8) », rapport Power BI `powerbi/Olist360_Qualite.pbip` |

## Relancer
```
sqlcmd -S .\SQL2025 -E -f 65001 -i sql\01_base.sql   (puis 02, 03, 04, 05)
powershell -File ssis\generer_paquets.ps1 ; DTExec /F ssis\Master.dtsx
powershell -File ssas\construire_cube.ps1 -Traiter ; powershell -File ssas\requetes_mdx.ps1
docker compose -f elastic\docker-compose.yml up -d ; python elastic\creer_dashboard.py
python scripts\listener.py  |  python scripts\planificateur.py  |  python scripts\simulateur.py
python powerbi\generer_pbip.py   puis ouvrir powerbi\Olist360.pbip ; powershell -File docs\exporter_pdf.ps1
python scripts\validation.py ; python docs\figures.py ; python docs\build_rapport.py
```

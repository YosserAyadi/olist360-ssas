# Olist 360 — entrepôt de données, cube SSAS et tableau de bord

Projet BI sur les données e-commerce Olist (Brésil, 2016–2018) : SQL Server, SSIS, cube SSAS multidimensionnel (MOLAP),
Elasticsearch/Kibana pour le temps réel, Power BI sur le cube, Databricks pour l'historique,
et un **gardien qualité IA (règle R8)** qui met en quarantaine les commandes atypiques avant le chargement de l'entrepôt.

- **Rapport :** `docs/Rapport_Olist360.pdf`
- **Résultat de chaque étape :** `docs/resultats_etapes.md`
- **Rapport Power BI :** `powerbi/Olist360.pbip` (export PDF : `powerbi/Olist360_PowerBI.pdf`)
- **Gardien qualité IA (R8) :** `ml/README.md`

## Prérequis (Windows)
- SQL Server 2025 Developer, instance `SQL2025` (moteur + SSIS) et une instance SSAS **multidimensionnelle** `SQL2025MD`
  (`scripts/install_ssas_md.ps1`)
- SQL Server Management Studio 22 (ses DLL AMO servent à construire le cube)
- Python 3.12+ : `pip install pyodbc pandas requests watchdog apscheduler elasticsearch matplotlib python-docx pymupdf`
  et, pour R8 : `pip install scikit-learn shap joblib`
- Docker Desktop (Elasticsearch + Kibana 8.15), Power BI Desktop
- Facultatif : Databricks CLI (profil `olist`) pour l'historique ; changez `host` dans `databricks/databricks.yml` pour votre espace

## Données
Les CSV ne sont pas dans le dépôt (121 Mo). Téléchargez le jeu Kaggle « Brazilian E-Commerce Public Dataset by Olist »
et placez les 9 fichiers CSV dans `data/raw/`. `data/export/` (export Databricks) est aussi régénéré.

## Lancer
```
sqlcmd -S .\SQL2025 -E -f 65001 -i sql\01_base.sql      (puis 02, 03, 04, 05)
powershell -File ssis\generer_paquets.ps1 ; DTExec /F ssis\Master.dtsx
jupyter notebook ml\01_gardien_ia_extraction_entrainement.ipynb      (entraîne le modèle R8 sur l'entrepôt)
powershell -File ssas\construire_cube.ps1 -Traiter ; powershell -File ssas\requetes_mdx.ps1
docker compose -f elastic\docker-compose.yml up -d ; python elastic\creer_dashboard.py
python scripts\listener.py   |   python scripts\planificateur.py   |   python scripts\simulateur.py
python powerbi\generer_pbip.py   puis ouvrir powerbi\Olist360.pbip dans Power BI Desktop
python docs\figures.py ; python docs\build_rapport.py ; powershell -File docs\exporter_pdf.ps1
```

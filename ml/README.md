# R8 · Gardien qualité IA

Règle de qualité **apprise** qui complète les règles R1 à R7 de `etl.p_valider` : elle repère les commandes qui passent
toutes les règles mais ne ressemblent à rien de connu dans l'historique (prix ×100, frais de port aberrants, paiement
incohérent avec les ventes, délai impossible pour la distance).

## Étape 1 : extraction et entraînement (`01_gardien_ia_extraction_entrainement.ipynb`)

- **Données** : l'entrepôt `dw` (lots historiques S1). Si SQL Server n'est pas joignable, le notebook recalcule les mêmes tables à partir de `data/export/*.csv`.
- **13 variables au grain commande**, en deux familles : *montants* (prix comparé à sa catégorie, frais de port, ratio payé / attendu…) et *logistique* (délais, distance, vitesse).
- **Modèle** : un Isolation Forest par famille, plus une **enveloppe apprise** (minimum et maximum de chaque variable dans l'historique). Seuil de quarantaine : 1 % des commandes.
- **Explication** : SHAP, traduit en phrase française (le futur `motif` de `etl.quarantaine`).
- **Évaluation** : injection d'erreurs qui passent R1–R7, dans 500 commandes test jamais vues.

```
pip install scikit-learn shap pandas matplotlib joblib pyodbc
cd ml
jupyter notebook 01_gardien_ia_extraction_entrainement.ipynb
```

Sorties : `ml/modeles/gardien_if-v1.joblib` (modèles, références, enveloppe, seuil) et `ml/sorties/` (anomalies historiques, évaluation).

## Prochaines étapes

2. `scripts/gardien_ia.py` : score du lot courant → `etl.quarantaine` (règle R8), appelé par `Incremental.dtsx` et le listener.
3. Injection d'erreurs dans `simulateur.py`, suivi des versions avec MLflow.
4. Tableau de bord Kibana « Qualité IA » et page Power BI « Qualité des données ».

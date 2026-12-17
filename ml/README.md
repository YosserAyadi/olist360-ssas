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
| `scripts/gardien_ia.py` | `scorer <batch_id>` · `liste [--toutes]` · `decider <order_id> NORMALE\|ERREUR` · `liberer` |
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

## Prochaines étapes

3. Injection d'erreurs « R8 » dans `simulateur.py` (vérité terrain dans le flux), suivi des versions avec MLflow, ré-entraînement à partir des décisions.
4. Tableau de bord Kibana « Qualité IA » et page Power BI « Qualité des données ».

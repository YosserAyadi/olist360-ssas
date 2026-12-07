# Power BI — tableau de bord Q1 à Q7 sur le cube MOLAP Olist360

Prérequis : le service `SQL Server Analysis Services (SQL2025MD)` tourne et la base `Olist360` est traitée
(`powershell -File ssas\construire_cube.ps1 -Traiter` si besoin).

## Connexion
1. Double-cliquer `powerbi\Olist360_cube.pbids` (ou Accueil > Obtenir des données > Base de données Analysis Services :
   serveur `localhost\SQL2025MD`, base `Olist360`, mode **Se connecter en direct**).
2. Le volet Données affiche les mesures (Ventes, Livraison, Paiement, mesures calculées) et les 7 dimensions.
3. Enregistrer sous `powerbi\Olist360.pbix`.

## Une page par question (valeurs attendues : `docs\resultats\Qx.csv`)
| Page | Visuel | Champs |
|---|---|---|
| Q1 Ventes | Graphique en courbes + histogramme groupé | Axe : Temps > Calendrier (Mois) ; Valeurs : CA, CA EUR. Second visuel : Produit > Catégorie, CA, légende Année, filtre Top N = 10 |
| Q2 États | Matrice + carte remplie | Lignes : Géographie > État ; colonnes : Produit > Catégorie ; valeur : CA |
| Q3 Livraison | Histogramme + tableau | Géographie > État, Taux de retard, Délai moyen (j) ; tableau Vendeur, Nb livraisons, Taux de retard (filtre Nb livraisons ≥ 100) |
| Q4 Satisfaction | Histogramme | Profil Livraison > Tranche de retard ; Note moyenne |
| Q5 Paiement | Anneau + carte | Paiement > Type de paiement ; Valeur payée ; Échéances moyennes |
| Q6 Vendeurs | Tableau | Vendeur, CA, Taux de retard, Retard moyen (j), Note moyenne ; Top N = 10 sur CA |
| Q7 Météo | Histogramme | Profil Livraison > Tranche de pluie ; Taux de retard, Pluie moyenne (mm) |

Ajouter sur chaque page un segment Temps > Année. Faire une capture par page pour la partie 5 du rapport
et vérifier qu'elle donne les mêmes totaux que le CSV correspondant (rapprochement).

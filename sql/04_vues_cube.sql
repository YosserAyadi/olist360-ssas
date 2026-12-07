/* Couche de présentation lue par le cube SSAS (vue de source de données) + compte de service SSAS.
   sqlcmd -S .\SQL2025 -E -f 65001 -i sql\04_vues_cube.sql */
SET NOCOUNT ON;
USE Olist360DW;
GO
IF SCHEMA_ID('cube') IS NULL EXEC('CREATE SCHEMA cube');
GO
CREATE OR ALTER VIEW cube.v_Temps AS
SELECT date_sk,
       ISNULL(CONVERT(nvarchar(10), date_complete, 103), N'Inconnue') AS lib_jour,
       ISNULL(cle_mois, -1) AS cle_mois, ISNULL(lib_mois_annee, N'Inconnu') AS lib_mois,
       ISNULL(cle_trimestre, -1) AS cle_trimestre, ISNULL(lib_trimestre, N'Inconnu') AS lib_trimestre,
       ISNULL(CAST(annee AS int), -1) AS annee, ISNULL(CAST(annee AS nvarchar(4)), N'Inconnue') AS lib_annee
FROM dw.D_Temps;
GO
CREATE OR ALTER VIEW cube.v_Produit AS
SELECT produit_sk, product_id, categorie, ISNULL(categorie_en, categorie) AS categorie_en FROM dw.D_Produit;
GO
CREATE OR ALTER VIEW cube.v_Vendeur AS
SELECT vendeur_sk, seller_id, ISNULL(ville, N'Inconnue') AS ville, ISNULL(etat, '??') AS etat FROM dw.D_Vendeur;
GO
CREATE OR ALTER VIEW cube.v_Geographie AS
SELECT geo_sk, CONCAT(ville, N' (', etat, N')') AS lib_ville, etat, ISNULL(nom_etat, N'Inconnu') AS nom_etat,
       ISNULL(region, N'Inconnue') AS region
FROM dw.D_Geographie;
GO
CREATE OR ALTER VIEW cube.v_Client AS
SELECT client_sk, customer_unique_id, ISNULL(ville, N'Inconnue') AS ville, ISNULL(etat, '??') AS etat,
       CASE est_courant WHEN 1 THEN N'Version courante' ELSE N'Version historique' END AS version
FROM dw.D_Client;
GO
CREATE OR ALTER VIEW cube.v_Paiement AS
SELECT paiement_sk, type_paiement, ISNULL(lib_paiement, type_paiement) AS lib_paiement FROM dw.D_Paiement;
GO
CREATE OR ALTER VIEW cube.v_Profil_Livraison AS
SELECT profil_sk, ordre_retard, tranche_retard, ordre_pluie, tranche_pluie FROM dw.D_Profil_Livraison;
GO
CREATE OR ALTER VIEW cube.v_F_Ventes AS
SELECT date_sk, produit_sk, vendeur_sk, geo_sk, client_sk, ca, frais_port, ISNULL(ca_eur, 0) AS ca_eur, nb_articles
FROM dw.F_Ventes;
GO
CREATE OR ALTER VIEW cube.v_F_Livraison AS
SELECT date_sk, vendeur_sk, geo_sk, client_sk, profil_sk, jours_retard, delai_total, ind_retard,
       ISNULL(CAST(note AS int), 0) AS note, nb_avis, ISNULL(precipitation_mm, 0) AS precipitation_mm, nb_livraisons
FROM dw.F_Livraison;
GO
CREATE OR ALTER VIEW cube.v_F_Paiement AS
SELECT date_sk, paiement_sk, valeur_payee, ISNULL(valeur_payee_eur, 0) AS valeur_payee_eur, nb_echeances, nb_paiements
FROM dw.F_Paiement;
GO
/* le service SSAS (compte virtuel) lit l'entrepôt */
IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'NT Service\MSOLAP$SQL2025MD')
    CREATE LOGIN [NT Service\MSOLAP$SQL2025MD] FROM WINDOWS;
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'NT Service\MSOLAP$SQL2025MD')
    CREATE USER [NT Service\MSOLAP$SQL2025MD] FOR LOGIN [NT Service\MSOLAP$SQL2025MD];
ALTER ROLE db_datareader ADD MEMBER [NT Service\MSOLAP$SQL2025MD];
GO
PRINT 'Vues du cube créées.';

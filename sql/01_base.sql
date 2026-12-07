/* Olist 360 — base Olist360DW : staging (stg), entrepôt (dw), suivi ETL (etl).
   Exécution : sqlcmd -S .\SQL2025 -E -i sql\01_base.sql  (rejouable : recrée tout) */
SET NOCOUNT ON;
IF DB_ID('Olist360DW') IS NULL CREATE DATABASE Olist360DW;
GO
ALTER DATABASE Olist360DW SET RECOVERY SIMPLE;
GO
USE Olist360DW;
GO
IF SCHEMA_ID('stg') IS NULL EXEC('CREATE SCHEMA stg');
IF SCHEMA_ID('dw')  IS NULL EXEC('CREATE SCHEMA dw');
IF SCHEMA_ID('etl') IS NULL EXEC('CREATE SCHEMA etl');
GO
/* ---------- suppression (ordre : faits, dimensions, staging) ---------- */
DROP TABLE IF EXISTS dw.F_Ventes, dw.F_Livraison, dw.F_Paiement;
DROP TABLE IF EXISTS dw.D_Temps, dw.D_Produit, dw.D_Vendeur, dw.D_Geographie, dw.D_Client,
                     dw.D_Paiement, dw.D_Profil_Livraison;
DROP TABLE IF EXISTS stg.lignes_brut, stg.paiements_brut, stg.avis_brut, stg.lignes, stg.paiements, stg.avis,
                     stg.taux_change, stg.meteo, stg.geolocalisation, stg.ref_etats;
DROP TABLE IF EXISTS etl.journal_lots, etl.rejets;
GO
/* =====================  ZONE DE STAGING  =====================
   *_brut : texte tel que reçu (export Databricks ou JSON simulé), vidé et rechargé à chaque lot. */
CREATE TABLE stg.lignes_brut (          -- une ligne = un article de commande
    batch_id            varchar(40)   NOT NULL,
    source              varchar(20)   NOT NULL,   -- S1_OLIST | S2_SIMULE
    ligne_no            int           NOT NULL,
    order_id            varchar(64)   NULL,
    order_item_id       varchar(10)   NULL,
    order_status        varchar(30)   NULL,
    product_id          varchar(64)   NULL,
    product_category    nvarchar(100) NULL,
    category_en         nvarchar(100) NULL,
    seller_id           varchar(64)   NULL,
    seller_city         nvarchar(100) NULL,
    seller_state        varchar(10)   NULL,
    customer_unique_id  varchar(64)   NULL,
    customer_zip        varchar(10)   NULL,
    customer_city       nvarchar(100) NULL,
    customer_state      varchar(10)   NULL,
    purchase_ts         varchar(30)   NULL,
    approved_ts         varchar(30)   NULL,
    carrier_ts          varchar(30)   NULL,
    delivered_ts        varchar(30)   NULL,
    estimated_ts        varchar(30)   NULL,
    price               varchar(30)   NULL,
    freight             varchar(30)   NULL,
    maj_ts              varchar(30)   NULL,      -- version de l'enregistrement (R1)
    contenu_brut        nvarchar(max) NULL
);
CREATE TABLE stg.paiements_brut (
    batch_id varchar(40) NOT NULL, source varchar(20) NOT NULL, ligne_no int NOT NULL,
    order_id varchar(64) NULL, payment_sequential varchar(10) NULL, payment_type varchar(30) NULL,
    payment_installments varchar(10) NULL, payment_value varchar(30) NULL, purchase_ts varchar(30) NULL,
    maj_ts varchar(30) NULL, contenu_brut nvarchar(max) NULL
);
CREATE TABLE stg.avis_brut (
    batch_id varchar(40) NOT NULL, source varchar(20) NOT NULL, ligne_no int NOT NULL,
    order_id varchar(64) NULL, review_score varchar(10) NULL, review_ts varchar(30) NULL,
    contenu_brut nvarchar(max) NULL
);
/* lignes validées et typées */
CREATE TABLE stg.lignes (
    batch_id varchar(40) NOT NULL, source varchar(20) NOT NULL,
    order_id varchar(64) NOT NULL, order_item_id int NOT NULL, order_status varchar(30) NOT NULL,
    product_id varchar(64) NOT NULL, product_category nvarchar(100) NOT NULL, category_en nvarchar(100) NULL,
    seller_id varchar(64) NOT NULL, seller_city nvarchar(100) NULL, seller_state char(2) NULL,
    customer_unique_id varchar(64) NOT NULL, customer_zip char(5) NULL,
    customer_city nvarchar(100) NOT NULL, customer_state char(2) NOT NULL,
    purchase_ts datetime2(0) NOT NULL, approved_ts datetime2(0) NULL, carrier_ts datetime2(0) NULL,
    delivered_ts datetime2(0) NULL, estimated_ts datetime2(0) NULL,
    price decimal(12,2) NOT NULL, freight decimal(12,2) NOT NULL, maj_ts datetime2(0) NOT NULL,
    CONSTRAINT PK_stg_lignes PRIMARY KEY (order_id, order_item_id)
);
CREATE TABLE stg.paiements (
    batch_id varchar(40) NOT NULL, order_id varchar(64) NOT NULL, payment_sequential int NOT NULL,
    payment_type varchar(30) NOT NULL, payment_installments int NOT NULL, payment_value decimal(12,2) NOT NULL,
    purchase_ts datetime2(0) NOT NULL,
    CONSTRAINT PK_stg_paiements PRIMARY KEY (order_id, payment_sequential)
);
CREATE TABLE stg.avis (
    batch_id varchar(40) NOT NULL, order_id varchar(64) NOT NULL PRIMARY KEY,
    review_score tinyint NOT NULL, review_ts datetime2(0) NULL
);
/* référentiels externes */
CREATE TABLE stg.taux_change (date_taux date NOT NULL PRIMARY KEY, brl_eur decimal(10,6) NOT NULL,
                              origine varchar(20) NOT NULL);   -- API | REPORT (dernier taux connu)
CREATE TABLE stg.meteo (etat char(2) NOT NULL, date_meteo date NOT NULL, precipitation_mm decimal(7,2) NOT NULL,
                        CONSTRAINT PK_stg_meteo PRIMARY KEY (etat, date_meteo));
CREATE TABLE stg.geolocalisation (zip_prefix char(5) NOT NULL PRIMARY KEY, latitude decimal(9,6) NULL,
                                  longitude decimal(9,6) NULL, ville nvarchar(100) NULL, etat char(2) NULL);
CREATE TABLE stg.ref_etats (etat char(2) NOT NULL PRIMARY KEY, nom_etat nvarchar(40) NOT NULL,
                            region nvarchar(20) NOT NULL, capitale nvarchar(40) NOT NULL,
                            latitude decimal(9,6) NOT NULL, longitude decimal(9,6) NOT NULL);
GO
/* =====================  SUIVI ETL  ===================== */
CREATE TABLE etl.journal_lots (
    batch_id varchar(40) NOT NULL PRIMARY KEY, source varchar(20) NOT NULL, fichier nvarchar(260) NULL,
    debut datetime2(0) NOT NULL, fin datetime2(0) NULL, statut varchar(20) NOT NULL,
    lignes_lues int NULL, lignes_chargees int NULL, lignes_rejetees int NULL, doublons_ecartes int NULL,
    controle_ok bit NULL, message nvarchar(4000) NULL
);
CREATE TABLE etl.rejets (
    rejet_id bigint IDENTITY PRIMARY KEY, batch_id varchar(40) NOT NULL, source varchar(30) NOT NULL,
    ligne_no int NULL, cle nvarchar(200) NULL, regle varchar(5) NOT NULL, motif nvarchar(400) NOT NULL,
    contenu_brut nvarchar(max) NULL, horodatage datetime2(0) NOT NULL DEFAULT SYSDATETIME()
);
GO
/* =====================  ENTREPÔT (constellation)  ===================== */
CREATE TABLE dw.D_Temps (
    date_sk int NOT NULL PRIMARY KEY,           -- AAAAMMJJ ; -1 = inconnue
    date_complete date NULL, jour tinyint NULL, lib_jour nvarchar(10) NULL,
    mois tinyint NULL, lib_mois nvarchar(12) NULL, cle_mois int NULL, lib_mois_annee nvarchar(20) NULL,
    trimestre tinyint NULL, cle_trimestre int NULL, lib_trimestre nvarchar(10) NULL, annee smallint NULL
);
CREATE TABLE dw.D_Produit (
    produit_sk int IDENTITY(1,1) PRIMARY KEY, product_id varchar(64) NOT NULL UNIQUE,
    categorie nvarchar(100) NOT NULL, categorie_en nvarchar(100) NULL
);
CREATE TABLE dw.D_Vendeur (
    vendeur_sk int IDENTITY(1,1) PRIMARY KEY, seller_id varchar(64) NOT NULL UNIQUE,
    ville nvarchar(100) NULL, etat char(2) NULL
);
CREATE TABLE dw.D_Geographie (
    geo_sk int IDENTITY(1,1) PRIMARY KEY, ville nvarchar(100) NOT NULL, etat char(2) NOT NULL,
    nom_etat nvarchar(40) NULL, region nvarchar(20) NULL, latitude decimal(9,6) NULL, longitude decimal(9,6) NULL,
    CONSTRAINT UQ_geo UNIQUE (ville, etat)
);
CREATE TABLE dw.D_Client (                      -- SCD Type 2 sur la localisation
    client_sk int IDENTITY(1,1) PRIMARY KEY, customer_unique_id varchar(64) NOT NULL,
    ville nvarchar(100) NULL, etat char(2) NULL,
    date_debut datetime2(0) NOT NULL, date_fin datetime2(0) NULL, est_courant bit NOT NULL
);
CREATE INDEX IX_client_bk ON dw.D_Client (customer_unique_id, est_courant);
CREATE TABLE dw.D_Paiement (
    paiement_sk int IDENTITY(1,1) PRIMARY KEY, type_paiement varchar(30) NOT NULL UNIQUE, lib_paiement nvarchar(40) NULL
);
CREATE TABLE dw.D_Profil_Livraison (            -- dimension « fourre-tout » (junk) : tranches retard × pluie
    profil_sk int NOT NULL PRIMARY KEY, tranche_retard nvarchar(30) NOT NULL, ordre_retard tinyint NOT NULL,
    tranche_pluie nvarchar(30) NOT NULL, ordre_pluie tinyint NOT NULL
);
CREATE TABLE dw.F_Ventes (                      -- grain : un article de commande
    order_id varchar(64) NOT NULL, order_item_id int NOT NULL,
    date_sk int NOT NULL REFERENCES dw.D_Temps, produit_sk int NOT NULL REFERENCES dw.D_Produit,
    vendeur_sk int NOT NULL REFERENCES dw.D_Vendeur, geo_sk int NOT NULL REFERENCES dw.D_Geographie,
    client_sk int NOT NULL REFERENCES dw.D_Client,
    statut varchar(30) NOT NULL, ca decimal(12,2) NOT NULL, frais_port decimal(12,2) NOT NULL,
    ca_eur decimal(12,2) NULL, nb_articles int NOT NULL DEFAULT 1, batch_id varchar(40) NOT NULL,
    CONSTRAINT PK_F_Ventes PRIMARY KEY (order_id, order_item_id)
);
CREATE TABLE dw.F_Livraison (                   -- grain : une commande livrée × un vendeur
    order_id varchar(64) NOT NULL, vendeur_sk int NOT NULL REFERENCES dw.D_Vendeur,
    date_sk int NOT NULL REFERENCES dw.D_Temps, geo_sk int NOT NULL REFERENCES dw.D_Geographie,
    client_sk int NOT NULL REFERENCES dw.D_Client, profil_sk int NOT NULL REFERENCES dw.D_Profil_Livraison,
    jours_retard int NOT NULL, delai_total int NOT NULL, delai_approbation_h int NULL, delai_transport int NULL,
    ind_retard tinyint NOT NULL, note tinyint NULL, nb_avis int NOT NULL, precipitation_mm decimal(8,2) NULL,
    nb_livraisons int NOT NULL DEFAULT 1, batch_id varchar(40) NOT NULL,
    CONSTRAINT PK_F_Livraison PRIMARY KEY (order_id, vendeur_sk)
);
CREATE TABLE dw.F_Paiement (                    -- grain : une ligne de paiement
    order_id varchar(64) NOT NULL, payment_sequential int NOT NULL,
    date_sk int NOT NULL REFERENCES dw.D_Temps, paiement_sk int NOT NULL REFERENCES dw.D_Paiement,
    valeur_payee decimal(12,2) NOT NULL, valeur_payee_eur decimal(12,2) NULL, nb_echeances int NOT NULL,
    nb_paiements int NOT NULL DEFAULT 1, batch_id varchar(40) NOT NULL,
    CONSTRAINT PK_F_Paiement PRIMARY KEY (order_id, payment_sequential)
);
GO
PRINT 'Olist360DW créée.';

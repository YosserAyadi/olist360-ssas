/* Référentiels et dimensions générées : États brésiliens (R4), D_Temps, D_Profil_Livraison, membres « Inconnu » (-1).
   sqlcmd -S .\SQL2025 -E -f 65001 -i sql\02_referentiels.sql */
SET NOCOUNT ON;
USE Olist360DW;
GO
/* 27 unités fédératives (IBGE) : région, capitale et coordonnées de la capitale (points de l'API météo) */
TRUNCATE TABLE stg.ref_etats;
INSERT stg.ref_etats (etat, nom_etat, region, capitale, latitude, longitude) VALUES
 ('AC',N'Acre',N'Norte',N'Rio Branco',-9.974700,-67.810000), ('AL',N'Alagoas',N'Nordeste',N'Maceió',-9.665800,-35.735000),
 ('AP',N'Amapá',N'Norte',N'Macapá',0.034900,-51.069400),    ('AM',N'Amazonas',N'Norte',N'Manaus',-3.119000,-60.021700),
 ('BA',N'Bahia',N'Nordeste',N'Salvador',-12.971400,-38.501400), ('CE',N'Ceará',N'Nordeste',N'Fortaleza',-3.731900,-38.526700),
 ('DF',N'Distrito Federal',N'Centro-Oeste',N'Brasília',-15.793900,-47.882800),
 ('ES',N'Espírito Santo',N'Sudeste',N'Vitória',-20.315500,-40.312800), ('GO',N'Goiás',N'Centro-Oeste',N'Goiânia',-16.686900,-49.264800),
 ('MA',N'Maranhão',N'Nordeste',N'São Luís',-2.529700,-44.302800),  ('MT',N'Mato Grosso',N'Centro-Oeste',N'Cuiabá',-15.601400,-56.097900),
 ('MS',N'Mato Grosso do Sul',N'Centro-Oeste',N'Campo Grande',-20.469700,-54.620100),
 ('MG',N'Minas Gerais',N'Sudeste',N'Belo Horizonte',-19.916700,-43.934500), ('PA',N'Pará',N'Norte',N'Belém',-1.455800,-48.490200),
 ('PB',N'Paraíba',N'Nordeste',N'João Pessoa',-7.119500,-34.845000), ('PR',N'Paraná',N'Sul',N'Curitiba',-25.428400,-49.273300),
 ('PE',N'Pernambuco',N'Nordeste',N'Recife',-8.047600,-34.877000),  ('PI',N'Piauí',N'Nordeste',N'Teresina',-5.089200,-42.801900),
 ('RJ',N'Rio de Janeiro',N'Sudeste',N'Rio de Janeiro',-22.906800,-43.172900),
 ('RN',N'Rio Grande do Norte',N'Nordeste',N'Natal',-5.794500,-35.211000),
 ('RS',N'Rio Grande do Sul',N'Sul',N'Porto Alegre',-30.034600,-51.217700), ('RO',N'Rondônia',N'Norte',N'Porto Velho',-8.761200,-63.900400),
 ('RR',N'Roraima',N'Norte',N'Boa Vista',2.823500,-60.675800),       ('SC',N'Santa Catarina',N'Sul',N'Florianópolis',-27.595400,-48.548000),
 ('SP',N'São Paulo',N'Sudeste',N'São Paulo',-23.550500,-46.633300), ('SE',N'Sergipe',N'Nordeste',N'Aracaju',-10.947200,-37.073100),
 ('TO',N'Tocantins',N'Norte',N'Palmas',-10.249100,-48.324300);
GO
/* D_Temps : calendrier 2016-01-01 → 2027-12-31 + membre -1 */
DELETE dw.D_Temps;
INSERT dw.D_Temps (date_sk) VALUES (-1);
;WITH n AS (SELECT TOP (DATEDIFF(day,'2016-01-01','2027-12-31')+1)
                   DATEADD(day, ROW_NUMBER() OVER (ORDER BY (SELECT NULL))-1, CAST('2016-01-01' AS date)) d
            FROM sys.all_objects a CROSS JOIN sys.all_objects b)
INSERT dw.D_Temps
SELECT CONVERT(int, FORMAT(d,'yyyyMMdd')), d, DAY(d), FORMAT(d,'dddd','fr-FR'),
       MONTH(d), FORMAT(d,'MMMM','fr-FR'), YEAR(d)*100+MONTH(d), FORMAT(d,'MMM yyyy','fr-FR'),
       DATEPART(quarter,d), YEAR(d)*10+DATEPART(quarter,d), CONCAT('T',DATEPART(quarter,d),' ',YEAR(d)), YEAR(d)
FROM n;
GO
/* D_Profil_Livraison : tranches d'analyse (choix de présentation, pas des règles métier) */
DELETE dw.D_Profil_Livraison;
;WITH r AS (SELECT * FROM (VALUES (1,N'En avance / à l''heure'),(2,N'1 à 3 jours'),(3,N'4 à 7 jours'),
                                  (4,N'8 à 14 jours'),(5,N'Plus de 14 jours')) v(o,t)),
      p AS (SELECT * FROM (VALUES (1,N'Sec (0 mm)'),(2,N'Faible (< 10 mm)'),(3,N'Modérée (10 à 50 mm)'),
                                  (4,N'Forte (> 50 mm)'),(5,N'Inconnue')) v(o,t))
INSERT dw.D_Profil_Livraison SELECT r.o*10+p.o, r.t, r.o, p.t, p.o FROM r CROSS JOIN p;
INSERT dw.D_Profil_Livraison VALUES (-1, N'Non applicable', 99, N'Non applicable', 99);
GO
/* membres « Inconnu » (-1) : les faits dont la dimension est introuvable pointent ici */
DELETE dw.D_Produit WHERE produit_sk = -1;   SET IDENTITY_INSERT dw.D_Produit ON;
INSERT dw.D_Produit (produit_sk, product_id, categorie, categorie_en) VALUES (-1,'INCONNU',N'Inconnue',N'Unknown');
SET IDENTITY_INSERT dw.D_Produit OFF;
DELETE dw.D_Vendeur WHERE vendeur_sk = -1;   SET IDENTITY_INSERT dw.D_Vendeur ON;
INSERT dw.D_Vendeur (vendeur_sk, seller_id, ville, etat) VALUES (-1,'INCONNU',N'Inconnue','??');
SET IDENTITY_INSERT dw.D_Vendeur OFF;
DELETE dw.D_Geographie WHERE geo_sk = -1;    SET IDENTITY_INSERT dw.D_Geographie ON;
INSERT dw.D_Geographie (geo_sk, ville, etat, nom_etat, region) VALUES (-1,N'Inconnue','??',N'Inconnu',N'Inconnue');
SET IDENTITY_INSERT dw.D_Geographie OFF;
DELETE dw.D_Client WHERE client_sk = -1;     SET IDENTITY_INSERT dw.D_Client ON;
INSERT dw.D_Client (client_sk, customer_unique_id, ville, etat, date_debut, date_fin, est_courant)
VALUES (-1,'INCONNU',N'Inconnue','??','1900-01-01',NULL,1);
SET IDENTITY_INSERT dw.D_Client OFF;
DELETE dw.D_Paiement WHERE paiement_sk = -1; SET IDENTITY_INSERT dw.D_Paiement ON;
INSERT dw.D_Paiement (paiement_sk, type_paiement, lib_paiement) VALUES (-1,'inconnu',N'Inconnu');
SET IDENTITY_INSERT dw.D_Paiement OFF;
GO
PRINT 'Référentiels chargés.';

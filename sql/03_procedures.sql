/* Procédures ETL appelées par les paquets SSIS (une tâche « Exécuter SQL » par procédure).
   Ordre d'un lot : p_debut_lot → p_importer_s1 (chargement initial seulement) → p_valider
                    → p_charger_dimensions → p_charger_faits → p_fin_lot   (p_echec_lot sur erreur)
   sqlcmd -S .\SQL2025 -E -f 65001 -i sql\03_procedures.sql */
SET NOCOUNT ON;
USE Olist360DW;
GO
/* tables d'atterrissage de l'export Databricks (S1) : mêmes colonnes que le CSV, sans batch_id */
DROP TABLE IF EXISTS stg.import_lignes, stg.import_paiements, stg.import_avis, stg.import_geo;
CREATE TABLE stg.import_lignes (order_id varchar(64), order_item_id varchar(10), order_status varchar(30),
    product_id varchar(64), product_category nvarchar(100), category_en nvarchar(100), seller_id varchar(64),
    seller_city nvarchar(100), seller_state varchar(10), customer_unique_id varchar(64), customer_zip varchar(10),
    customer_city nvarchar(100), customer_state varchar(10), purchase_ts varchar(30), approved_ts varchar(30),
    carrier_ts varchar(30), delivered_ts varchar(30), estimated_ts varchar(30), price varchar(30), freight varchar(30));
CREATE TABLE stg.import_paiements (order_id varchar(64), payment_sequential varchar(10), payment_type varchar(30),
    payment_installments varchar(10), payment_value varchar(30), purchase_ts varchar(30));
CREATE TABLE stg.import_avis (order_id varchar(64), review_score varchar(10), review_ts varchar(30));
CREATE TABLE stg.import_geo (zip_prefix varchar(10), latitude varchar(30), longitude varchar(30),
    ville nvarchar(100), etat varchar(10));
GO
CREATE OR ALTER PROCEDURE etl.p_debut_lot @batch_id varchar(40), @source varchar(20), @fichier nvarchar(260) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    -- rejouabilité : relancer un lot efface ses traces précédentes (rejets, journal) puis le retraite
    DELETE etl.rejets WHERE batch_id = @batch_id;
    DELETE etl.journal_lots WHERE batch_id = @batch_id;
    INSERT etl.journal_lots (batch_id, source, fichier, debut, statut) VALUES (@batch_id, @source, @fichier, SYSDATETIME(), 'EN_COURS');
END
GO
/* S1 : copie l'export Databricks (déjà chargé par BULK INSERT dans stg.import_*) dans les tables *_brut du lot */
CREATE OR ALTER PROCEDURE etl.p_importer_s1 @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON;
    DELETE stg.lignes_brut WHERE batch_id <> @batch_id OR batch_id = @batch_id;      -- staging vidé à chaque lot
    DELETE stg.paiements_brut; DELETE stg.avis_brut;
    INSERT stg.lignes_brut (batch_id, source, ligne_no, order_id, order_item_id, order_status, product_id, product_category,
        category_en, seller_id, seller_city, seller_state, customer_unique_id, customer_zip, customer_city, customer_state,
        purchase_ts, approved_ts, carrier_ts, delivered_ts, estimated_ts, price, freight, maj_ts, contenu_brut)
    SELECT @batch_id, 'S1_OLIST', ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) + 1, order_id, order_item_id, order_status,
        product_id, product_category, category_en, seller_id, seller_city, seller_state, customer_unique_id, customer_zip,
        customer_city, customer_state, purchase_ts, approved_ts, carrier_ts, delivered_ts, estimated_ts, price, freight,
        purchase_ts, NULL
    FROM stg.import_lignes;
    INSERT stg.paiements_brut (batch_id, source, ligne_no, order_id, payment_sequential, payment_type, payment_installments,
        payment_value, purchase_ts, maj_ts)
    SELECT @batch_id, 'S1_OLIST', ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) + 1, order_id, payment_sequential, payment_type,
        payment_installments, payment_value, purchase_ts, purchase_ts FROM stg.import_paiements;
    INSERT stg.avis_brut (batch_id, source, ligne_no, order_id, review_score, review_ts)
    SELECT @batch_id, 'S1_OLIST', ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) + 1, order_id, review_score, review_ts
    FROM stg.import_avis;
    -- géolocalisation : une ligne par préfixe postal (regroupée dans Databricks)
    TRUNCATE TABLE stg.geolocalisation;
    INSERT stg.geolocalisation
    SELECT RIGHT('00000' + zip_prefix, 5), TRY_CONVERT(decimal(9,6), latitude), TRY_CONVERT(decimal(9,6), longitude),
           ville, UPPER(etat)
    FROM stg.import_geo WHERE zip_prefix IS NOT NULL;
END
GO
/* Validation : règles R1 à R7. Écrit stg.lignes / stg.paiements / stg.avis et etl.rejets. */
CREATE OR ALTER PROCEDURE etl.p_valider @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON;
    TRUNCATE TABLE stg.lignes; TRUNCATE TABLE stg.paiements; TRUNCATE TABLE stg.avis;

    /* 1. typage (R5 : conversion des dates texte en date et heure) et nettoyage des formats */
    SELECT b.batch_id, b.source, b.ligne_no, b.contenu_brut,
           LTRIM(RTRIM(b.order_id)) order_id, TRY_CONVERT(int, b.order_item_id) order_item_id,
           LOWER(LTRIM(RTRIM(b.order_status))) order_status, LTRIM(RTRIM(b.product_id)) product_id,
           -- R2 : catégorie manquante → « Non renseignée »
           COALESCE(NULLIF(LTRIM(RTRIM(b.product_category)), N''), N'Non renseignée') product_category,
           COALESCE(NULLIF(LTRIM(RTRIM(b.category_en)), N''),
                    CASE WHEN NULLIF(LTRIM(RTRIM(b.product_category)), N'') IS NULL THEN N'Not specified' END) category_en,
           LTRIM(RTRIM(b.seller_id)) seller_id,
           -- normalisation des villes : minuscules, sans accents
           CAST(LOWER(LTRIM(RTRIM(b.seller_city))) COLLATE SQL_Latin1_General_CP1253_CI_AI AS varchar(100)) seller_city,
           UPPER(LTRIM(RTRIM(b.seller_state))) seller_state,
           LTRIM(RTRIM(b.customer_unique_id)) customer_unique_id,
           -- R3 : préfixe postal sur 5 chiffres
           RIGHT('00000' + LTRIM(RTRIM(b.customer_zip)), 5) customer_zip,
           CAST(LOWER(LTRIM(RTRIM(b.customer_city))) COLLATE SQL_Latin1_General_CP1253_CI_AI AS varchar(100)) customer_city,
           UPPER(LTRIM(RTRIM(b.customer_state))) customer_state,
           b.purchase_ts purchase_txt, b.delivered_ts delivered_txt,
           TRY_CONVERT(datetime2(0), b.purchase_ts, 120) purchase_ts, TRY_CONVERT(datetime2(0), b.approved_ts, 120) approved_ts,
           TRY_CONVERT(datetime2(0), b.carrier_ts, 120) carrier_ts, TRY_CONVERT(datetime2(0), b.delivered_ts, 120) delivered_ts,
           TRY_CONVERT(datetime2(0), b.estimated_ts, 120) estimated_ts,
           TRY_CONVERT(decimal(12,2), b.price) price, TRY_CONVERT(decimal(12,2), b.freight) freight,
           COALESCE(TRY_CONVERT(datetime2(0), b.maj_ts, 120), TRY_CONVERT(datetime2(0), b.purchase_ts, 120)) maj_ts,
           CAST(NULL AS varchar(5)) regle, CAST(NULL AS nvarchar(400)) motif
    INTO #l FROM stg.lignes_brut b WHERE b.batch_id = @batch_id;

    /* 2. règles de rejet, évaluées ligne par ligne (première règle violée retenue) */
    UPDATE #l SET regle = 'R5', motif = N'Date illisible ou champ obligatoire absent'
    WHERE purchase_ts IS NULL OR order_id IS NULL OR order_item_id IS NULL OR product_id IS NULL OR seller_id IS NULL
       OR customer_unique_id IS NULL OR (delivered_txt IS NOT NULL AND delivered_ts IS NULL);
    UPDATE #l SET regle = 'R4', motif = CONCAT(N'État client inconnu : ', customer_state)
    WHERE regle IS NULL AND customer_state NOT IN (SELECT etat FROM stg.ref_etats);
    UPDATE #l SET regle = 'R6', motif = CONCAT(N'Prix ≤ 0 ou non numérique : ', price)
    WHERE regle IS NULL AND (price IS NULL OR price <= 0);
    UPDATE #l SET regle = 'R7', motif = N'Date de livraison antérieure à la date d''achat'
    WHERE regle IS NULL AND delivered_ts < purchase_ts;
    /* une commande dont une ligne est invalide est rejetée en entier (ses autres lignes suivent la même règle) */
    UPDATE l SET regle = x.regle, motif = CONCAT(N'Commande rejetée avec sa ligne invalide : ', x.motif)
    FROM #l l CROSS APPLY (SELECT TOP 1 regle, motif FROM #l i WHERE i.order_id = l.order_id AND i.regle IS NOT NULL
                           AND i.maj_ts = l.maj_ts ORDER BY i.ligne_no) x
    WHERE l.regle IS NULL;

    INSERT etl.rejets (batch_id, source, ligne_no, cle, regle, motif, contenu_brut)
    SELECT @batch_id, source, ligne_no, CONCAT(order_id, '#', order_item_id), regle, motif,
           COALESCE(contenu_brut, CONCAT_WS('|', order_id, order_item_id, product_id, seller_id, customer_state, purchase_txt, price))
    FROM #l WHERE regle IS NOT NULL;

    /* 3. R1 : doublons sur (order_id, order_item_id) → garder la version la plus récente (maj_ts), écarter et journaliser */
    ;WITH d AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY order_id, order_item_id ORDER BY maj_ts DESC, ligne_no DESC) rn
                FROM #l WHERE regle IS NULL)
    UPDATE d SET regle = 'R1', motif = N'Doublon écarté : version plus récente conservée' WHERE rn > 1;
    INSERT etl.rejets (batch_id, source, ligne_no, cle, regle, motif, contenu_brut)
    SELECT @batch_id, source, ligne_no, CONCAT(order_id, '#', order_item_id), 'R1', motif,
           COALESCE(contenu_brut, CONCAT_WS('|', order_id, order_item_id, maj_ts))
    FROM #l WHERE regle = 'R1';

    INSERT stg.lignes
    SELECT batch_id, source, order_id, order_item_id, COALESCE(order_status, 'unknown'), product_id, product_category, category_en,
           seller_id, seller_city, NULLIF(seller_state, ''), customer_unique_id, customer_zip, customer_city, customer_state,
           purchase_ts, approved_ts, carrier_ts, delivered_ts, estimated_ts, price, COALESCE(freight, 0), maj_ts
    FROM #l WHERE regle IS NULL;

    /* paiements : suivent leur commande ; R1 et R6 (montant négatif) */
    SELECT p.ligne_no, p.source, p.order_id, TRY_CONVERT(int, p.payment_sequential) seq, LOWER(p.payment_type) payment_type,
           COALESCE(TRY_CONVERT(int, p.payment_installments), 1) inst, TRY_CONVERT(decimal(12,2), p.payment_value) val,
           TRY_CONVERT(datetime2(0), p.purchase_ts, 120) purchase_ts,
           COALESCE(TRY_CONVERT(datetime2(0), p.maj_ts, 120), TRY_CONVERT(datetime2(0), p.purchase_ts, 120)) maj_ts,
           p.contenu_brut, CAST(NULL AS varchar(5)) regle, CAST(NULL AS nvarchar(400)) motif
    INTO #p FROM stg.paiements_brut p WHERE p.batch_id = @batch_id;
    UPDATE #p SET regle = 'R5', motif = N'Paiement : date ou séquence illisible' WHERE purchase_ts IS NULL OR seq IS NULL OR val IS NULL;
    UPDATE #p SET regle = 'R6', motif = CONCAT(N'Montant payé négatif : ', val) WHERE regle IS NULL AND val < 0;
    UPDATE p SET regle = l.regle, motif = N'Paiement d''une commande rejetée'
    FROM #p p JOIN (SELECT order_id, MIN(regle) regle FROM #l WHERE regle <> 'R1' GROUP BY order_id) l ON l.order_id = p.order_id
    WHERE p.regle IS NULL AND NOT EXISTS (SELECT 1 FROM stg.lignes s WHERE s.order_id = p.order_id);
    ;WITH d AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY order_id, seq ORDER BY maj_ts DESC, ligne_no DESC) rn FROM #p WHERE regle IS NULL)
    UPDATE d SET regle = 'R1', motif = N'Doublon de paiement écarté' WHERE rn > 1;
    INSERT etl.rejets (batch_id, source, ligne_no, cle, regle, motif, contenu_brut)
    SELECT @batch_id, CONCAT(source, '/paiements'), ligne_no, CONCAT(order_id, '#', seq), regle, motif,
           COALESCE(contenu_brut, CONCAT_WS('|', order_id, seq, payment_type, val))
    FROM #p WHERE regle IS NOT NULL;
    INSERT stg.paiements SELECT @batch_id, order_id, seq, COALESCE(payment_type, 'not_defined'), inst, val, purchase_ts
    FROM #p WHERE regle IS NULL;

    /* avis : R1 (une note par commande, la plus récente), note entre 1 et 5 */
    SELECT a.ligne_no, a.source, a.order_id, TRY_CONVERT(tinyint, a.review_score) score,
           TRY_CONVERT(datetime2(0), a.review_ts, 120) review_ts, a.contenu_brut,
           ROW_NUMBER() OVER (PARTITION BY a.order_id ORDER BY TRY_CONVERT(datetime2(0), a.review_ts, 120) DESC, a.ligne_no DESC) rn
    INTO #a FROM stg.avis_brut a WHERE a.batch_id = @batch_id;
    INSERT etl.rejets (batch_id, source, ligne_no, cle, regle, motif, contenu_brut)
    SELECT @batch_id, CONCAT(source, '/avis'), ligne_no, order_id,
           CASE WHEN rn > 1 THEN 'R1' ELSE 'R5' END,
           CASE WHEN rn > 1 THEN N'Avis en double : une occurrence par commande' ELSE N'Note hors de 1..5' END,
           COALESCE(contenu_brut, CONCAT_WS('|', order_id, score))
    FROM #a WHERE rn > 1 OR score IS NULL OR score NOT BETWEEN 1 AND 5;
    INSERT stg.avis SELECT @batch_id, order_id, score, review_ts FROM #a WHERE rn = 1 AND score BETWEEN 1 AND 5;
END
GO
/* Dimensions : SCD1 (Produit, Vendeur, Géographie, Paiement), SCD2 (Client) */
CREATE OR ALTER PROCEDURE etl.p_charger_dimensions @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON;
    MERGE dw.D_Produit AS d
    USING (SELECT product_id, MAX(product_category) categorie, MAX(category_en) categorie_en FROM stg.lignes GROUP BY product_id) s
    ON d.product_id = s.product_id
    WHEN MATCHED AND (d.categorie <> s.categorie OR ISNULL(d.categorie_en, N'') <> ISNULL(s.categorie_en, N''))
        THEN UPDATE SET categorie = s.categorie, categorie_en = s.categorie_en
    WHEN NOT MATCHED THEN INSERT (product_id, categorie, categorie_en) VALUES (s.product_id, s.categorie, s.categorie_en);

    MERGE dw.D_Vendeur AS d
    USING (SELECT seller_id, MAX(seller_city) ville, MAX(seller_state) etat FROM stg.lignes GROUP BY seller_id) s
    ON d.seller_id = s.seller_id
    WHEN MATCHED AND (ISNULL(d.ville, N'') <> ISNULL(s.ville, N'') OR ISNULL(d.etat, '') <> ISNULL(s.etat, ''))
        THEN UPDATE SET ville = s.ville, etat = s.etat
    WHEN NOT MATCHED THEN INSERT (seller_id, ville, etat) VALUES (s.seller_id, s.ville, s.etat);

    MERGE dw.D_Geographie AS d
    USING (SELECT g.ville, g.etat, r.nom_etat, r.region, c.lat, c.lon
           FROM (SELECT DISTINCT customer_city ville, customer_state etat FROM stg.lignes) g
           JOIN stg.ref_etats r ON r.etat = g.etat
           OUTER APPLY (SELECT AVG(latitude) lat, AVG(longitude) lon FROM stg.geolocalisation x
                        WHERE x.ville = g.ville AND x.etat = g.etat) c) s
    ON d.ville = s.ville AND d.etat = s.etat
    WHEN MATCHED AND d.latitude IS NULL AND s.lat IS NOT NULL THEN UPDATE SET latitude = s.lat, longitude = s.lon
    WHEN NOT MATCHED THEN INSERT (ville, etat, nom_etat, region, latitude, longitude)
                          VALUES (s.ville, s.etat, s.nom_etat, s.region, s.lat, s.lon);

    MERGE dw.D_Paiement AS d
    USING (SELECT DISTINCT payment_type FROM stg.paiements) s ON d.type_paiement = s.payment_type
    WHEN NOT MATCHED THEN INSERT (type_paiement, lib_paiement) VALUES (s.payment_type,
        CASE s.payment_type WHEN 'credit_card' THEN N'Carte de crédit' WHEN 'boleto' THEN N'Boleto'
             WHEN 'voucher' THEN N'Bon d''achat' WHEN 'debit_card' THEN N'Carte de débit' ELSE N'Non défini' END);

    /* D_Client — SCD Type 2 sur (ville, État) : une nouvelle version à chaque changement de localisation */
    ;WITH obs AS (SELECT customer_unique_id cuid, customer_city ville, customer_state etat, MIN(purchase_ts) vu
                  FROM stg.lignes GROUP BY customer_unique_id, customer_city, customer_state),
          seq AS (SELECT o.*, LAG(ville) OVER (PARTITION BY cuid ORDER BY vu) v_prec, LAG(etat) OVER (PARTITION BY cuid ORDER BY vu) e_prec,
                         ROW_NUMBER() OVER (PARTITION BY cuid ORDER BY vu) rn FROM obs o)
    SELECT s.cuid, s.ville, s.etat, s.vu, s.rn INTO #chg
    FROM seq s
    LEFT JOIN dw.D_Client c ON c.customer_unique_id = s.cuid AND c.est_courant = 1
    WHERE (s.rn = 1 AND (c.client_sk IS NULL OR c.ville <> s.ville OR c.etat <> s.etat) AND (c.date_debut IS NULL OR s.vu >= c.date_debut))
       OR (s.rn > 1 AND (s.ville <> s.v_prec OR s.etat <> s.e_prec));
    -- fermeture de la version courante
    UPDATE c SET date_fin = x.premier, est_courant = 0
    FROM dw.D_Client c JOIN (SELECT cuid, MIN(vu) premier FROM #chg GROUP BY cuid) x ON x.cuid = c.customer_unique_id
    WHERE c.est_courant = 1;
    -- nouvelles versions
    INSERT dw.D_Client (customer_unique_id, ville, etat, date_debut, date_fin, est_courant)
    SELECT cuid, ville, etat, vu, LEAD(vu) OVER (PARTITION BY cuid ORDER BY vu),
           CASE WHEN LEAD(vu) OVER (PARTITION BY cuid ORDER BY vu) IS NULL THEN 1 ELSE 0 END
    FROM #chg;
END
GO
/* Faits : MERGE sur la clé métier (rejouable sans doublon) ; dimension introuvable → membre -1 */
CREATE OR ALTER PROCEDURE etl.p_charger_faits @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON;
    /* clés de substitution (Lookup) */
    SELECT l.*, CONVERT(int, FORMAT(l.purchase_ts, 'yyyyMMdd')) date_sk,
           ISNULL(p.produit_sk, -1) produit_sk, ISNULL(v.vendeur_sk, -1) vendeur_sk, ISNULL(g.geo_sk, -1) geo_sk,
           ISNULL(c.client_sk, -1) client_sk, t.brl_eur
    INTO #f
    FROM stg.lignes l
    LEFT JOIN dw.D_Produit p ON p.product_id = l.product_id
    LEFT JOIN dw.D_Vendeur v ON v.seller_id = l.seller_id
    LEFT JOIN dw.D_Geographie g ON g.ville = l.customer_city AND g.etat = l.customer_state
    OUTER APPLY (SELECT TOP 1 client_sk FROM dw.D_Client c
                 WHERE c.customer_unique_id = l.customer_unique_id
                 ORDER BY CASE WHEN l.purchase_ts >= c.date_debut AND (c.date_fin IS NULL OR l.purchase_ts < c.date_fin) THEN 0 ELSE 1 END,
                          c.date_debut) c
    OUTER APPLY (SELECT TOP 1 brl_eur FROM stg.taux_change WHERE date_taux <= CAST(l.purchase_ts AS date) ORDER BY date_taux DESC) t0
    OUTER APPLY (SELECT COALESCE(t0.brl_eur, (SELECT TOP 1 brl_eur FROM stg.taux_change ORDER BY date_taux)) brl_eur) t;
    UPDATE #f SET date_sk = -1 WHERE date_sk NOT IN (SELECT date_sk FROM dw.D_Temps);

    /* F_Ventes : commandes non annulées (BR besoin « CA … pour les commandes non annulées ») */
    MERGE dw.F_Ventes AS f
    USING (SELECT * FROM #f WHERE order_status NOT IN ('canceled', 'unavailable')) s
    ON f.order_id = s.order_id AND f.order_item_id = s.order_item_id
    WHEN MATCHED THEN UPDATE SET date_sk = s.date_sk, produit_sk = s.produit_sk, vendeur_sk = s.vendeur_sk, geo_sk = s.geo_sk,
        client_sk = s.client_sk, statut = s.order_status, ca = s.price, frais_port = s.freight,
        ca_eur = ROUND(s.price * s.brl_eur, 2), batch_id = @batch_id
    WHEN NOT MATCHED THEN INSERT (order_id, order_item_id, date_sk, produit_sk, vendeur_sk, geo_sk, client_sk, statut, ca, frais_port, ca_eur, batch_id)
        VALUES (s.order_id, s.order_item_id, s.date_sk, s.produit_sk, s.vendeur_sk, s.geo_sk, s.client_sk, s.order_status, s.price,
                s.freight, ROUND(s.price * s.brl_eur, 2), @batch_id);
    -- une commande passée à « annulée » sort des ventes
    DELETE f FROM dw.F_Ventes f JOIN #f s ON s.order_id = f.order_id AND s.order_item_id = f.order_item_id
    WHERE s.order_status IN ('canceled', 'unavailable');

    /* F_Livraison : commandes livrées (dates présentes), grain commande × vendeur */
    ;WITH liv AS (
        SELECT order_id, vendeur_sk, MIN(date_sk) date_sk, MIN(geo_sk) geo_sk, MIN(client_sk) client_sk, MIN(customer_state) etat,
               MIN(purchase_ts) achat, MIN(approved_ts) approbation, MIN(carrier_ts) transporteur, MAX(delivered_ts) livraison,
               MIN(estimated_ts) estimee
        FROM #f WHERE order_status = 'delivered' AND delivered_ts IS NOT NULL AND estimated_ts IS NOT NULL
        GROUP BY order_id, vendeur_sk),
    m AS (
        SELECT l.*, DATEDIFF(day, CAST(l.estimee AS date), CAST(l.livraison AS date)) ecart,
               DATEDIFF(day, l.achat, l.livraison) delai_total, DATEDIFF(hour, l.achat, l.approbation) delai_approbation_h,
               DATEDIFF(day, l.transporteur, l.livraison) delai_transport, a.review_score note, pl.precip
        FROM liv l
        LEFT JOIN stg.avis a ON a.order_id = l.order_id
        OUTER APPLY (SELECT CASE WHEN COUNT(*) > 0 THEN SUM(precipitation_mm) END precip FROM stg.meteo mt
                     WHERE mt.etat = l.etat
                       AND mt.date_meteo BETWEEN CAST(COALESCE(l.transporteur, l.approbation, l.achat) AS date) AND CAST(l.livraison AS date)) pl),
    s AS (
        SELECT m.*, CASE WHEN ecart > 0 THEN ecart ELSE 0 END jours_retard, CASE WHEN ecart > 0 THEN 1 ELSE 0 END ind_retard,
               (CASE WHEN ecart <= 0 THEN 1 WHEN ecart <= 3 THEN 2 WHEN ecart <= 7 THEN 3 WHEN ecart <= 14 THEN 4 ELSE 5 END) * 10
             + (CASE WHEN precip IS NULL THEN 5 WHEN precip = 0 THEN 1 WHEN precip < 10 THEN 2 WHEN precip <= 50 THEN 3 ELSE 4 END) profil_sk
        FROM m)
    MERGE dw.F_Livraison AS f
    USING s ON f.order_id = s.order_id AND f.vendeur_sk = s.vendeur_sk
    WHEN MATCHED THEN UPDATE SET date_sk = s.date_sk, geo_sk = s.geo_sk, client_sk = s.client_sk, profil_sk = s.profil_sk,
        jours_retard = s.jours_retard, delai_total = s.delai_total, delai_approbation_h = s.delai_approbation_h,
        delai_transport = s.delai_transport, ind_retard = s.ind_retard, note = COALESCE(s.note, f.note),
        nb_avis = CASE WHEN COALESCE(s.note, f.note) IS NULL THEN 0 ELSE 1 END, precipitation_mm = s.precip, batch_id = @batch_id
    WHEN NOT MATCHED THEN INSERT (order_id, vendeur_sk, date_sk, geo_sk, client_sk, profil_sk, jours_retard, delai_total,
        delai_approbation_h, delai_transport, ind_retard, note, nb_avis, precipitation_mm, batch_id)
        VALUES (s.order_id, s.vendeur_sk, s.date_sk, s.geo_sk, s.client_sk, s.profil_sk, s.jours_retard, s.delai_total,
                s.delai_approbation_h, s.delai_transport, s.ind_retard, s.note, CASE WHEN s.note IS NULL THEN 0 ELSE 1 END,
                s.precip, @batch_id);

    /* F_Paiement */
    MERGE dw.F_Paiement AS f
    USING (SELECT p.order_id, p.payment_sequential, ISNULL(t.date_sk, -1) date_sk, ISNULL(d.paiement_sk, -1) paiement_sk,
                  p.payment_value, p.payment_installments, ROUND(p.payment_value * x.brl_eur, 2) val_eur
           FROM stg.paiements p
           LEFT JOIN dw.D_Temps t ON t.date_sk = CONVERT(int, FORMAT(p.purchase_ts, 'yyyyMMdd'))
           LEFT JOIN dw.D_Paiement d ON d.type_paiement = p.payment_type
           OUTER APPLY (SELECT COALESCE((SELECT TOP 1 brl_eur FROM stg.taux_change WHERE date_taux <= CAST(p.purchase_ts AS date) ORDER BY date_taux DESC),
                                        (SELECT TOP 1 brl_eur FROM stg.taux_change ORDER BY date_taux)) brl_eur) x) s
    ON f.order_id = s.order_id AND f.payment_sequential = s.payment_sequential
    WHEN MATCHED THEN UPDATE SET date_sk = s.date_sk, paiement_sk = s.paiement_sk, valeur_payee = s.payment_value,
        valeur_payee_eur = s.val_eur, nb_echeances = s.payment_installments, batch_id = @batch_id
    WHEN NOT MATCHED THEN INSERT (order_id, payment_sequential, date_sk, paiement_sk, valeur_payee, valeur_payee_eur, nb_echeances, batch_id)
        VALUES (s.order_id, s.payment_sequential, s.date_sk, s.paiement_sk, s.payment_value, s.val_eur, s.payment_installments, @batch_id);
END
GO
/* Contrôle systématique : lignes lues = chargées + rejetées + doublons écartés + mises en quarantaine (R8, sql/05_quarantaine.sql) */
CREATE OR ALTER PROCEDURE etl.p_fin_lot @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @lues int = (SELECT COUNT(*) FROM stg.lignes_brut WHERE batch_id = @batch_id),
            @chargees int = (SELECT COUNT(*) FROM stg.lignes WHERE batch_id = @batch_id),
            @rejetees int = (SELECT COUNT(*) FROM etl.rejets WHERE batch_id = @batch_id AND source NOT LIKE '%/%' AND regle <> 'R1'),
            @doublons int = (SELECT COUNT(*) FROM etl.rejets WHERE batch_id = @batch_id AND source NOT LIKE '%/%' AND regle = 'R1'),
            @quarantaine int = 0;
    IF OBJECT_ID('etl.quarantaine_lignes') IS NOT NULL
        SELECT @quarantaine = COUNT(*) FROM etl.quarantaine_lignes ql
        JOIN etl.quarantaine q ON q.quarantaine_id = ql.quarantaine_id
        WHERE q.batch_id = @batch_id AND ql.batch_id = @batch_id;
    UPDATE etl.journal_lots
    SET fin = SYSDATETIME(), statut = 'OK', lignes_lues = @lues, lignes_chargees = @chargees, lignes_rejetees = @rejetees,
        doublons_ecartes = @doublons,
        controle_ok = CASE WHEN @lues = @chargees + @rejetees + @doublons + @quarantaine THEN 1 ELSE 0 END,
        message = CONCAT(N'paiements : ', (SELECT COUNT(*) FROM stg.paiements), N' chargés ; avis : ', (SELECT COUNT(*) FROM stg.avis),
                         N' chargés ; quarantaine R8 : ', @quarantaine, N' lignes')
    WHERE batch_id = @batch_id;
    IF COL_LENGTH('etl.journal_lots', 'lignes_quarantaine') IS NOT NULL
        EXEC sp_executesql N'UPDATE etl.journal_lots SET lignes_quarantaine = @q WHERE batch_id = @b',
                           N'@q int, @b varchar(40)', @q = @quarantaine, @b = @batch_id;
    IF @lues <> @chargees + @rejetees + @doublons + @quarantaine
        THROW 50001, N'Contrôle de bouclage en échec : lues <> chargées + rejetées + doublons + quarantaine', 1;
END
GO
CREATE OR ALTER PROCEDURE etl.p_echec_lot @batch_id varchar(40), @message nvarchar(4000) = NULL
AS
    UPDATE etl.journal_lots SET fin = SYSDATETIME(), statut = 'ECHEC', message = @message WHERE batch_id = @batch_id;
GO
PRINT 'Procédures ETL créées.';
GO
/* Après un appel d'API (S3 / S4) : recalcul des montants EUR et des précipitations / profils de livraison */
CREATE OR ALTER PROCEDURE etl.p_actualiser_referentiels
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE f SET ca_eur = ROUND(f.ca * x.brl_eur, 2)
    FROM dw.F_Ventes f JOIN dw.D_Temps t ON t.date_sk = f.date_sk
    CROSS APPLY (SELECT TOP 1 brl_eur FROM stg.taux_change WHERE date_taux <= t.date_complete ORDER BY date_taux DESC) x
    WHERE f.ca_eur IS NULL OR f.ca_eur <> ROUND(f.ca * x.brl_eur, 2);
    UPDATE f SET valeur_payee_eur = ROUND(f.valeur_payee * x.brl_eur, 2)
    FROM dw.F_Paiement f JOIN dw.D_Temps t ON t.date_sk = f.date_sk
    CROSS APPLY (SELECT TOP 1 brl_eur FROM stg.taux_change WHERE date_taux <= t.date_complete ORDER BY date_taux DESC) x
    WHERE f.valeur_payee_eur IS NULL OR f.valeur_payee_eur <> ROUND(f.valeur_payee * x.brl_eur, 2);
    -- précipitations encore inconnues (livraisons récentes) : recalcul sur la période de transport conservée
    UPDATE f SET precipitation_mm = p.precip,
                 profil_sk = (f.profil_sk / 10) * 10 + CASE WHEN p.precip = 0 THEN 1 WHEN p.precip < 10 THEN 2 WHEN p.precip <= 50 THEN 3 ELSE 4 END
    FROM dw.F_Livraison f
    JOIN dw.D_Geographie g ON g.geo_sk = f.geo_sk
    JOIN dw.D_Temps t ON t.date_sk = f.date_sk
    CROSS APPLY (SELECT SUM(precipitation_mm) precip, COUNT(*) n FROM stg.meteo m
                 WHERE m.etat = g.etat AND m.date_meteo BETWEEN DATEADD(day, f.delai_total - ISNULL(f.delai_transport, f.delai_total), t.date_complete)
                                                         AND DATEADD(day, f.delai_total, t.date_complete)) p
    WHERE f.precipitation_mm IS NULL AND p.n > 0;
END
GO

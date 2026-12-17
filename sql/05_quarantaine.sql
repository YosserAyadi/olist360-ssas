/* R8 — Gardien qualité IA : quarantaine des commandes atypiques (à exécuter après 01 à 04 ; rejouable).
   Les commandes que scripts/gardien_ia.py juge anormales sont retirées du staging du lot (stg.lignes / paiements / avis),
   conservées dans etl.quarantaine_* puis, après décision d'un analyste :
     ERREUR  → elles restent écartées ;
     NORMALE → etl.p_liberer_quarantaine les recharge dans l'entrepôt (python scripts\gardien_ia.py liberer).
   sqlcmd -S .\SQL2025 -E -f 65001 -i sql\05_quarantaine.sql   (puis relancer sql\03_procedures.sql : p_fin_lot compte la quarantaine) */
SET NOCOUNT ON;
USE Olist360DW;
GO
IF OBJECT_ID('etl.quarantaine') IS NULL
CREATE TABLE etl.quarantaine (
    quarantaine_id   bigint IDENTITY PRIMARY KEY,
    batch_id         varchar(40)   NOT NULL,
    order_id         varchar(64)   NOT NULL,
    score_anomalie   decimal(8,4)  NOT NULL,          -- score R8 normalisé (> seuil du modèle = quarantaine)
    famille          varchar(20)   NOT NULL,          -- montants | logistique | enveloppe
    motif            nvarchar(400) NOT NULL,          -- explication SHAP en français
    version_modele   varchar(20)   NOT NULL,
    nb_lignes        int           NULL,
    horodatage       datetime2(0)  NOT NULL DEFAULT SYSDATETIME(),
    decision         varchar(10)   NULL CONSTRAINT CK_quarantaine_decision CHECK (decision IN ('ERREUR', 'NORMALE')),
    decide_le        datetime2(0)  NULL,
    libere_le        datetime2(0)  NULL,
    batch_liberation varchar(40)   NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_quarantaine_lot')
    CREATE INDEX IX_quarantaine_lot ON etl.quarantaine (batch_id, order_id);
/* copies des lignes mises de côté : mêmes colonnes que le staging, précédées de quarantaine_id */
IF OBJECT_ID('etl.quarantaine_lignes') IS NULL
    SELECT TOP 0 CAST(NULL AS bigint) AS quarantaine_id, * INTO etl.quarantaine_lignes FROM stg.lignes;
IF OBJECT_ID('etl.quarantaine_paiements') IS NULL
    SELECT TOP 0 CAST(NULL AS bigint) AS quarantaine_id, * INTO etl.quarantaine_paiements FROM stg.paiements;
IF OBJECT_ID('etl.quarantaine_avis') IS NULL
    SELECT TOP 0 CAST(NULL AS bigint) AS quarantaine_id, * INTO etl.quarantaine_avis FROM stg.avis;
IF COL_LENGTH('etl.journal_lots', 'lignes_quarantaine') IS NULL
    ALTER TABLE etl.journal_lots ADD lignes_quarantaine int NULL;
/* suivi du gardien par lot (écrit par gardien_ia.py scorer) : volume jugé, quarantaine, version du modèle */
IF OBJECT_ID('etl.r8_lots') IS NULL
CREATE TABLE etl.r8_lots (
    batch_id         varchar(40)  NOT NULL PRIMARY KEY,
    horodatage       datetime2(0) NOT NULL DEFAULT SYSDATETIME(),
    commandes        int          NOT NULL,
    commandes_jugees int          NOT NULL,
    en_quarantaine   int          NOT NULL,
    version_modele   varchar(20)  NOT NULL,
    seuil            decimal(8,4) NOT NULL
);
GO

/* Rejouabilité : relancer un lot efface sa quarantaine encore sans décision */
CREATE OR ALTER PROCEDURE etl.p_preparer_quarantaine @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @ids TABLE (id bigint PRIMARY KEY);
    INSERT @ids SELECT quarantaine_id FROM etl.quarantaine WHERE batch_id = @batch_id AND decision IS NULL;
    DELETE etl.quarantaine_lignes    WHERE quarantaine_id IN (SELECT id FROM @ids);
    DELETE etl.quarantaine_paiements WHERE quarantaine_id IN (SELECT id FROM @ids);
    DELETE etl.quarantaine_avis      WHERE quarantaine_id IN (SELECT id FROM @ids);
    DELETE etl.quarantaine           WHERE quarantaine_id IN (SELECT id FROM @ids);
END
GO

/* Après l'écriture des verdicts par gardien_ia.py : déplace les commandes du staging vers la quarantaine (transaction) */
CREATE OR ALTER PROCEDURE etl.p_mettre_en_quarantaine @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON; SET XACT_ABORT ON;
    BEGIN TRAN;
    UPDATE q SET nb_lignes = x.n
    FROM etl.quarantaine q
    JOIN (SELECT order_id, COUNT(*) n FROM stg.lignes WHERE batch_id = @batch_id GROUP BY order_id) x ON x.order_id = q.order_id
    WHERE q.batch_id = @batch_id AND q.nb_lignes IS NULL;

    INSERT etl.quarantaine_lignes    SELECT q.quarantaine_id, l.* FROM stg.lignes l
        JOIN etl.quarantaine q ON q.order_id = l.order_id AND q.batch_id = @batch_id WHERE l.batch_id = @batch_id;
    INSERT etl.quarantaine_paiements SELECT q.quarantaine_id, p.* FROM stg.paiements p
        JOIN etl.quarantaine q ON q.order_id = p.order_id AND q.batch_id = @batch_id WHERE p.batch_id = @batch_id;
    INSERT etl.quarantaine_avis      SELECT q.quarantaine_id, a.* FROM stg.avis a
        JOIN etl.quarantaine q ON q.order_id = a.order_id AND q.batch_id = @batch_id WHERE a.batch_id = @batch_id;

    DELETE l FROM stg.lignes l    JOIN etl.quarantaine q ON q.order_id = l.order_id AND q.batch_id = @batch_id WHERE l.batch_id = @batch_id;
    DELETE p FROM stg.paiements p JOIN etl.quarantaine q ON q.order_id = p.order_id AND q.batch_id = @batch_id WHERE p.batch_id = @batch_id;
    DELETE a FROM stg.avis a      JOIN etl.quarantaine q ON q.order_id = a.order_id AND q.batch_id = @batch_id WHERE a.batch_id = @batch_id;
    COMMIT;
END
GO

/* Décision de l'analyste sur la dernière mise en quarantaine non tranchée d'une commande */
CREATE OR ALTER PROCEDURE etl.p_decider_quarantaine @order_id varchar(64), @decision varchar(10)
AS
BEGIN
    SET NOCOUNT ON;
    IF @decision NOT IN ('ERREUR', 'NORMALE')
        THROW 50010, N'Décision attendue : ERREUR ou NORMALE', 1;
    UPDATE etl.quarantaine SET decision = @decision, decide_le = SYSDATETIME()
    WHERE quarantaine_id = (SELECT MAX(quarantaine_id) FROM etl.quarantaine WHERE order_id = @order_id AND decision IS NULL);
    IF @@ROWCOUNT = 0
        THROW 50011, N'Aucune quarantaine en attente pour cette commande', 1;
END
GO

/* Libération : les commandes jugées NORMALE reviennent dans le staging sous un nouveau lot,
   puis l'appelant enchaîne p_charger_dimensions et p_charger_faits (gardien_ia.py liberer).
   Si une commande a été mise en quarantaine plusieurs fois, sa version la plus récente (maj_ts) est rechargée. */
CREATE OR ALTER PROCEDURE etl.p_liberer_quarantaine @batch_id varchar(40)
AS
BEGIN
    SET NOCOUNT ON; SET XACT_ABORT ON;
    BEGIN TRAN;
    TRUNCATE TABLE stg.lignes; TRUNCATE TABLE stg.paiements; TRUNCATE TABLE stg.avis;
    SELECT quarantaine_id INTO #lib FROM etl.quarantaine WHERE decision = 'NORMALE' AND libere_le IS NULL;

    INSERT stg.lignes (batch_id, source, order_id, order_item_id, order_status, product_id, product_category, category_en,
                       seller_id, seller_city, seller_state, customer_unique_id, customer_zip, customer_city, customer_state,
                       purchase_ts, approved_ts, carrier_ts, delivered_ts, estimated_ts, price, freight, maj_ts)
    SELECT @batch_id, source, order_id, order_item_id, order_status, product_id, product_category, category_en,
           seller_id, seller_city, seller_state, customer_unique_id, customer_zip, customer_city, customer_state,
           purchase_ts, approved_ts, carrier_ts, delivered_ts, estimated_ts, price, freight, maj_ts
    FROM (SELECT l.*, ROW_NUMBER() OVER (PARTITION BY l.order_id, l.order_item_id ORDER BY l.maj_ts DESC, l.quarantaine_id DESC) rn
          FROM etl.quarantaine_lignes l WHERE l.quarantaine_id IN (SELECT quarantaine_id FROM #lib)) x
    WHERE rn = 1;

    INSERT stg.paiements (batch_id, order_id, payment_sequential, payment_type, payment_installments, payment_value, purchase_ts)
    SELECT @batch_id, order_id, payment_sequential, payment_type, payment_installments, payment_value, purchase_ts
    FROM (SELECT p.*, ROW_NUMBER() OVER (PARTITION BY p.order_id, p.payment_sequential ORDER BY p.quarantaine_id DESC) rn
          FROM etl.quarantaine_paiements p WHERE p.quarantaine_id IN (SELECT quarantaine_id FROM #lib)) x
    WHERE rn = 1;

    INSERT stg.avis (batch_id, order_id, review_score, review_ts)
    SELECT @batch_id, order_id, review_score, review_ts
    FROM (SELECT a.*, ROW_NUMBER() OVER (PARTITION BY a.order_id ORDER BY a.quarantaine_id DESC) rn
          FROM etl.quarantaine_avis a WHERE a.quarantaine_id IN (SELECT quarantaine_id FROM #lib)) x
    WHERE rn = 1;

    UPDATE etl.quarantaine SET libere_le = SYSDATETIME(), batch_liberation = @batch_id
    WHERE quarantaine_id IN (SELECT quarantaine_id FROM #lib);
    COMMIT;
END
GO
PRINT 'Quarantaine R8 créée.';

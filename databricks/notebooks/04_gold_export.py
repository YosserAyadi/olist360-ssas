# Databricks notebook source
# MAGIC %md
# MAGIC # 04 — Couche GOLD : extraits conformés + export CSV pour SSIS (chargement initial de SQL Server)
# MAGIC Un extrait par flux : `lignes` (grain article, colonnes de stg.import_lignes), `paiements`, `avis`, `geo`.
# MAGIC Dates au format `yyyy-MM-dd HH:mm:ss` (style 120 de SQL Server), UTF-8, un fichier CSV par extrait.

# COMMAND ----------

# MAGIC %run ./_commun

# COMMAND ----------

fmt = lambda c: F.date_format(c, "yyyy-MM-dd HH:mm:ss").alias(c)
o, c = spark.table(silver("commandes")), spark.table(silver("clients"))
lignes = (spark.table(silver("articles"))
          .join(o, "order_id").join(c, "customer_id")
          .join(spark.table(silver("produits")).select("product_id", "product_category", "category_en"), "product_id", "left")
          .join(spark.table(silver("vendeurs")).select("seller_id", "seller_city", "seller_state"), "seller_id", "left")
          .select("order_id", "order_item_id", "order_status", "product_id", "product_category", "category_en", "seller_id",
                  "seller_city", "seller_state", "customer_unique_id", "customer_zip", "customer_city", "customer_state",
                  fmt("purchase_ts"), fmt("approved_ts"), fmt("carrier_ts"), fmt("delivered_ts"), fmt("estimated_ts"),
                  "price", "freight"))
paiements = (spark.table(silver("paiements")).join(o.select("order_id", "purchase_ts"), "order_id")
             .select("order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value", fmt("purchase_ts")))
avis = spark.table(silver("avis")).select("order_id", "review_score", fmt("review_ts"))
geo = spark.table(silver("geolocalisation")).select("zip_prefix", "latitude", "longitude", "ville", "etat")

for nom, df in [("lignes", lignes), ("paiements", paiements), ("avis", avis), ("geo", geo)]:
    df.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(gold(nom))
    tmp = f"{EXPORT}/_tmp_{nom}"
    (spark.table(gold(nom)).coalesce(1).write.mode("overwrite").option("header", True).option("quoteAll", True)
     .option("encoding", "UTF-8").option("nullValue", "").option("emptyValue", "").csv(tmp))
    part = [f.path for f in dbutils.fs.ls(tmp) if f.name.startswith("part-")][0]
    dbutils.fs.cp(part, f"{EXPORT}/{nom}.csv")
    dbutils.fs.rm(tmp, True)
    print(f"{nom:10s} {spark.table(gold(nom)).count():>9,d} lignes -> {EXPORT}/{nom}.csv")

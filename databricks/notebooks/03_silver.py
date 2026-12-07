# Databricks notebook source
# MAGIC %md
# MAGIC # 03 — Couche SILVER : nettoyage lourd de l'historique (S1)
# MAGIC | Problème (partie 2) | Traitement |
# MAGIC |---|---|
# MAGIC | Avis en double | R1 : une occurrence par commande (la plus récente) |
# MAGIC | Géolocalisation répétée | regroupement par préfixe postal (coordonnées moyennes) |
# MAGIC | Catégorie absente | R2 : « Non renseignée » |
# MAGIC | Préfixes postaux sans zéros de tête | R3 : 5 chiffres complétés par des zéros |
# MAGIC | Villes avec / sans accents | minuscules sans accents |
# MAGIC | Dates en texte | R5 : conversion en date et heure |
# MAGIC | `product_name_lenght`, `product_description_lenght` | renommage à l'import |
# MAGIC | Catégories sans traduction anglaise | table de correspondance complétée |
# MAGIC Les règles R4, R6, R7 sont appliquées dans SQL Server par SSIS (communes à S1 et S2).

# COMMAND ----------

# MAGIC %run ./_commun

# COMMAND ----------

def cp(c): return F.lpad(F.trim(F.col(c)), 5, "0")

# commandes (R5)
o = spark.table(bronze("orders")).select(
    "order_id", "customer_id", F.lower(F.trim("order_status")).alias("order_status"),
    ts("order_purchase_timestamp").alias("purchase_ts"), ts("order_approved_at").alias("approved_ts"),
    ts("order_delivered_carrier_date").alias("carrier_ts"), ts("order_delivered_customer_date").alias("delivered_ts"),
    ts("order_estimated_delivery_date").alias("estimated_ts"))
o.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("commandes"))

# clients (R3 + villes normalisées)
c = spark.table(bronze("customers")).select("customer_id", "customer_unique_id", cp("customer_zip_code_prefix").alias("customer_zip"),
    sans_accents_minuscules("customer_city").alias("customer_city"), F.upper(F.trim("customer_state")).alias("customer_state"))
c.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("clients"))

s = spark.table(bronze("sellers")).select("seller_id", cp("seller_zip_code_prefix").alias("seller_zip"),
    sans_accents_minuscules("seller_city").alias("seller_city"), F.upper(F.trim("seller_state")).alias("seller_state"))
s.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("vendeurs"))

# table de correspondance des catégories complétée (2 catégories sans traduction dans le CSV)
tr = spark.table(bronze("category_translation")).select(F.trim("product_category_name").alias("product_category"),
                                                       F.trim("product_category_name_english").alias("category_en"))
complement = spark.createDataFrame([("pc_gamer", "pc_gamer"),
                                    ("portateis_cozinha_e_preparadores_de_alimentos", "portable_kitchen_and_food_preparers")],
                                   "product_category string, category_en string")
tr = tr.unionByName(complement.join(tr, "product_category", "left_anti"))
tr.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("traduction_categories"))

# produits (renommage des colonnes mal orthographiées, R2)
p = (spark.table(bronze("products"))
     .withColumnRenamed("product_name_lenght", "product_name_length")
     .withColumnRenamed("product_description_lenght", "product_description_length")
     .select("product_id", F.trim("product_category_name").alias("product_category"), "product_name_length",
             "product_description_length", "product_photos_qty", "product_weight_g")
     .join(tr, "product_category", "left")
     .withColumn("category_en", F.when(F.col("product_category").isNull(), "Not specified").otherwise(F.col("category_en")))
     .withColumn("product_category", F.coalesce("product_category", F.lit("Non renseignée"))))
p.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("produits"))

it = spark.table(bronze("order_items")).select("order_id", F.col("order_item_id").cast("int").alias("order_item_id"),
    "product_id", "seller_id", F.col("price").cast("decimal(12,2)").alias("price"),
    F.col("freight_value").cast("decimal(12,2)").alias("freight"))
it.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("articles"))

pa = spark.table(bronze("order_payments")).select("order_id", F.col("payment_sequential").cast("int").alias("payment_sequential"),
    F.trim("payment_type").alias("payment_type"), F.col("payment_installments").cast("int").alias("payment_installments"),
    F.col("payment_value").cast("decimal(12,2)").alias("payment_value"))
pa.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("paiements"))

# avis : R1, une occurrence par commande (la plus récente) ; titre et commentaire ignorés
rv = (spark.table(bronze("order_reviews"))
      .select("order_id", F.expr("try_cast(review_score as int)").alias("review_score"),
              ts("review_creation_date").alias("review_ts"), ts("review_answer_timestamp").alias("answer_ts"))
      .filter(F.col("review_score").between(1, 5))
      .withColumn("rn", F.row_number().over(Window.partitionBy("order_id").orderBy(F.col("answer_ts").desc_nulls_last())))
      .filter("rn = 1").drop("rn", "answer_ts"))
rv.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("avis"))

# géolocalisation : une ligne par préfixe (coordonnées moyennes, ville la plus fréquente), points hors Brésil exclus
g = (spark.table(bronze("geolocation"))
     .select(cp("geolocation_zip_code_prefix").alias("zip_prefix"), F.col("geolocation_lat").cast("double").alias("lat"),
             F.col("geolocation_lng").cast("double").alias("lng"), sans_accents_minuscules("geolocation_city").alias("ville"),
             F.upper("geolocation_state").alias("etat"))
     .filter(F.col("lat").between(-34, 6) & F.col("lng").between(-75, -28)))
ville_freq = (g.groupBy("zip_prefix", "ville", "etat").count()
              .withColumn("rn", F.row_number().over(Window.partitionBy("zip_prefix").orderBy(F.desc("count")))).filter("rn = 1"))
g = g.groupBy("zip_prefix").agg(F.avg("lat").alias("latitude"), F.avg("lng").alias("longitude")) \
     .join(ville_freq.select("zip_prefix", "ville", "etat"), "zip_prefix")
g.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(silver("geolocalisation"))

for t in ["commandes", "clients", "vendeurs", "produits", "articles", "paiements", "avis", "geolocalisation", "traduction_categories"]:
    print(f"{t:22s} {spark.table(silver(t)).count():>10,d}")

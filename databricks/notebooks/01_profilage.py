# Databricks notebook source
# MAGIC %md
# MAGIC # 01 — Profilage des données (méthode user-driven : vérifier que chaque besoin est réalisable)
# MAGIC Mesure chaque problème de qualité du tableau de la partie 2 sur les 9 CSV bruts, et les volumes de référence
# MAGIC (estimation du cube). Résultat : table `ssas_gold.profilage` + `export/profilage.json`.

# COMMAND ----------

# MAGIC %run ./_commun

# COMMAND ----------

import json
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CAT}.ssas_bronze COMMENT 'Olist 360 SSAS : copies brutes'")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CAT}.ssas_silver COMMENT 'Olist 360 SSAS : données nettoyées'")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CAT}.ssas_gold COMMENT 'Olist 360 SSAS : extraits conformés pour SQL Server'")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CAT}.ssas_gold.export COMMENT 'Export CSV vers SSIS'")
src = {k: lire_csv(v) for k, v in SOURCES.items()}
o, it, pay, rv, cu, se, pr, geo, tr = (src[k] for k in SOURCES)
res = []
def m(categorie, source, mesure, valeur):
    res.append((categorie, source, mesure, int(valeur) if valeur is not None else None))

# volumes
for k, df in src.items():
    m("Volume", k, "lignes", df.count())
m("Volume", "orders", "commandes distinctes", o.select("order_id").distinct().count())
m("Volume", "customers", "clients uniques (customer_unique_id)", cu.select("customer_unique_id").distinct().count())
m("Volume", "products", "produits", pr.select("product_id").distinct().count())
m("Volume", "sellers", "vendeurs", se.select("seller_id").distinct().count())
m("Volume", "products", "catégories (pt)", pr.select("product_category_name").distinct().na.drop().count())
m("Volume", "customers", "États clients", cu.select("customer_state").distinct().count())
m("Volume", "customers", "villes clientes (brutes)", cu.select("customer_state", "customer_city").distinct().count())
d = o.select(F.to_date(ts("order_purchase_timestamp")).alias("d"))
m("Volume", "orders", "jours avec achat", d.distinct().count())
m("Volume", "orders", "mois d'activité", d.select(F.date_trunc("month", "d")).distinct().count())

# doublons
m("Doublons", "order_reviews", "review_id présents plusieurs fois", rv.groupBy("review_id").count().filter("count > 1").count())
m("Doublons", "order_reviews", "commandes ayant plus d'un avis", rv.groupBy("order_id").count().filter("count > 1").count())
m("Doublons", "geolocation", "lignes", geo.count())
m("Doublons", "geolocation", "préfixes postaux distincts", geo.select("geolocation_zip_code_prefix").distinct().count())
m("Doublons", "geolocation", "lignes exactement répétées", geo.count() - geo.distinct().count())

# valeurs manquantes
m("Manquantes", "products", "produits sans catégorie", pr.filter(F.col("product_category_name").isNull()).count())
m("Manquantes", "orders", "date de livraison client vide", o.filter(F.col("order_delivered_customer_date").isNull()).count())
m("Manquantes", "orders", "date d'approbation vide", o.filter(F.col("order_approved_at").isNull()).count())
m("Manquantes", "orders", "livraison vide et statut annulé/en cours",
  o.filter(F.col("order_delivered_customer_date").isNull() & (F.col("order_status") != "delivered")).count())
m("Manquantes", "order_reviews", "titre vide", rv.filter(F.col("review_comment_title").isNull()).count())
m("Manquantes", "order_reviews", "commentaire vide", rv.filter(F.col("review_comment_message").isNull()).count())

# formats
m("Formats", "customers", "préfixes < 5 chiffres si lus comme entiers",
  cu.filter(F.col("customer_zip_code_prefix").cast("int") < 10000).count())
m("Formats", "customers", "villes distinctes après normalisation",
  cu.select("customer_state", sans_accents_minuscules("customer_city").alias("v")).distinct().count())
m("Formats", "geolocation", "villes brutes distinctes", geo.select("geolocation_state", "geolocation_city").distinct().count())
m("Formats", "geolocation", "villes distinctes après normalisation",
  geo.select("geolocation_state", sans_accents_minuscules("geolocation_city").alias("v")).distinct().count())
m("Formats", "products", "colonnes mal orthographiées (lenght)", sum("lenght" in c for c in pr.columns))
m("Formats", "orders", "dates d'achat stockées en texte (toutes)", o.count())

# incohérences
cats = pr.select("product_category_name").na.drop().distinct()
m("Incohérences", "products", "catégories sans traduction anglaise",
  cats.join(tr, "product_category_name", "left_anti").count())
m("Incohérences", "orders", "livraison antérieure à l'achat",
  o.filter(ts("order_delivered_customer_date") < ts("order_purchase_timestamp")).count())
m("Incohérences", "order_items", "prix ≤ 0", it.filter(F.col("price").cast("double") <= 0).count())

prof = spark.createDataFrame(res, "categorie string, source string, mesure string, valeur long")
prof.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(gold("profilage"))
manquantes_trad = [r[0] for r in cats.join(tr, "product_category_name", "left_anti").collect()]
dbutils.fs.put(f"{EXPORT}/profilage.json", json.dumps({"mesures": [dict(zip(["categorie", "source", "mesure", "valeur"], r)) for r in res],
                                                      "categories_sans_traduction": manquantes_trad}, ensure_ascii=False, indent=1), True)
display(prof)

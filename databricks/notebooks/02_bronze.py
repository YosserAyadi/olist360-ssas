# Databricks notebook source
# MAGIC %md
# MAGIC # 02 — Couche BRONZE : copie brute des 9 CSV Olist (tout en texte) + colonnes techniques

# COMMAND ----------

# MAGIC %run ./_commun

# COMMAND ----------

for table, fichier in SOURCES.items():
    (lire_csv(fichier).withColumn("_source_fichier", F.lit(fichier)).withColumn("_date_chargement", F.current_timestamp())
     .write.mode("overwrite").option("overwriteSchema", True).saveAsTable(bronze(table)))
    print(f"{table:22s} {spark.table(bronze(table)).count():>10,d}")

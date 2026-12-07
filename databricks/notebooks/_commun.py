# Databricks notebook source
# MAGIC %md
# MAGIC # Olist 360 (SSAS) — fonctions communes
# MAGIC Schémas `ssas_bronze`, `ssas_silver`, `ssas_gold` du catalogue `olist360` ; fichiers bruts lus dans le Volume
# MAGIC `/Volumes/olist360/bronze/raw` (9 CSV Kaggle) ; export vers `/Volumes/olist360/ssas_gold/export`.

# COMMAND ----------

from pyspark.sql import functions as F, Window

dbutils.widgets.text("catalog", "olist360")
dbutils.widgets.text("raw_path", "/Volumes/olist360/bronze/raw")
CAT = dbutils.widgets.get("catalog")
RAW = dbutils.widgets.get("raw_path")
EXPORT = f"/Volumes/{CAT}/ssas_gold/export"
spark.sql(f"USE CATALOG {CAT}")

def bronze(t): return f"{CAT}.ssas_bronze.{t}"
def silver(t): return f"{CAT}.ssas_silver.{t}"
def gold(t):   return f"{CAT}.ssas_gold.{t}"

SOURCES = {
    "orders": "olist_orders_dataset.csv", "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv", "order_reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv", "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv", "geolocation": "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

def lire_csv(fichier):
    df = (spark.read.option("header", True).option("multiLine", True).option("escape", '"')
          .option("encoding", "UTF-8").csv(f"{RAW}/{fichier}"))
    return df.toDF(*[c.replace("﻿", "").strip() for c in df.columns])

def sans_accents_minuscules(c):
    """Normalisation des villes : minuscules, sans accents, espaces réduits."""
    return F.regexp_replace(F.trim(F.translate(F.lower(F.col(c)), "áàâãäéèêëíìîïóòôõöúùûüçñ'", "aaaaaeeeeiiiiooooouuuucn ")), r"\s+", " ")

def ts(c):
    return F.expr(f"try_to_timestamp({c}, 'yyyy-MM-dd HH:mm:ss')")

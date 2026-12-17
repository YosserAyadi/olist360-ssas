"""Crée le tableau de bord Kibana « Olist 360 — Qualité IA (R8) » et resynchronise ses données depuis SQL Server.

1. publie dans Elasticsearch toute la quarantaine (etl.quarantaine) et les statistiques par lot (etl.r8_lots) ;
2. crée les vues de données, les visualisations Lens et le tableau de bord par l'API des objets enregistrés.

Panneaux : commandes jugées · mises en quarantaine · en attente de décision · erreurs confirmées · quarantaines dans
le temps par famille · répartition par famille · décisions des analystes · commandes jugées par version du modèle ·
dernières quarantaines avec leur explication. Plage « 24 dernières heures », rafraîchissement toutes les 10 secondes.
Écrit aussi elastic/olist360_kibana_qualite.ndjson (importable à la main : Gestion de la pile > Objets enregistrés).
Usage : python elastic/creer_dashboard_qualite.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from commun import ES_URL, connexion   # noqa: E402
import qualite_es                      # noqa: E402

KIBANA = "http://localhost:5601"
DVQ, DVL = "dv-olist-r8-quarantaines", "dv-olist-r8-lots"
COMPTE = {"label": "Commandes", "customLabel": True, "dataType": "number", "operationType": "count",
          "sourceField": "___records___", "isBucketed": False, "scale": "ratio", "params": {"emptyAsNull": True}}


def _lens(id_, titre, dv, type_vis, colonnes, ordre, visualisation, requete=""):
    return {"type": "lens", "id": id_, "attributes": {
        "title": titre, "visualizationType": type_vis,
        "state": {"datasourceStates": {"formBased": {"layers": {"l1": {"columns": colonnes, "columnOrder": ordre,
                                                                         "incompleteColumns": {}}}}},
                  "visualization": visualisation, "query": {"query": requete, "language": "kuery"},
                  "filters": [], "adHocDataViews": {}}},
        "references": [{"type": "index-pattern", "id": dv, "name": "indexpattern-datasource-layer-l1"}]}


def metrique(id_, titre, dv, operation="count", champ="___records___", requete="", decimales=0):
    c = {"label": titre, "customLabel": True, "dataType": "number", "operationType": operation, "sourceField": champ,
         "isBucketed": False, "scale": "ratio",
         "params": {"emptyAsNull": False, "format": {"id": "number", "params": {"decimals": decimales}}}}
    return _lens(id_, titre, dv, "lnsMetric", {"c1": c}, ["c1"],
                 {"layerId": "l1", "layerType": "data", "metricAccessor": "c1"}, requete)


def termes(champ, libelle, taille=10):
    return {"label": libelle, "customLabel": True, "dataType": "string", "operationType": "terms", "sourceField": champ,
            "isBucketed": True, "scale": "ordinal",
            "params": {"size": taille, "orderBy": {"type": "column", "columnId": "c2"}, "orderDirection": "desc",
                       "otherBucket": False, "missingBucket": False}}


def barres(id_, titre, dv, champ, libelle, mesure=None, type_serie="bar_horizontal"):
    cols = {"c1": termes(champ, libelle), "c2": mesure or COMPTE}
    vis = {"legend": {"isVisible": False, "position": "right"}, "valueLabels": "show", "preferredSeriesType": type_serie,
           "layers": [{"layerId": "l1", "accessors": ["c2"], "position": "top", "seriesType": type_serie,
                       "showGridlines": False, "layerType": "data", "xAccessor": "c1"}]}
    return _lens(id_, titre, dv, "lnsXY", cols, ["c1", "c2"], vis)


def anneau(id_, titre, dv, champ, libelle):
    cols = {"c1": termes(champ, libelle), "c2": COMPTE}
    vis = {"shape": "donut", "layers": [{"layerId": "l1", "layerType": "data", "primaryGroups": ["c1"], "metrics": ["c2"],
                                         "numberDisplay": "value", "categoryDisplay": "default", "legendDisplay": "show"}]}
    return _lens(id_, titre, dv, "lnsPie", cols, ["c1", "c2"], vis)


def dans_le_temps():
    cols = {"c1": {"label": "Heure", "dataType": "date", "operationType": "date_histogram", "sourceField": "@timestamp",
                   "isBucketed": True, "scale": "interval",
                   "params": {"interval": "auto", "includeEmptyRows": True, "dropPartials": False}},
            "c2": COMPTE, "c3": termes("famille", "Famille", 5)}
    vis = {"legend": {"isVisible": True, "position": "right"}, "valueLabels": "hide", "preferredSeriesType": "bar_stacked",
           "layers": [{"layerId": "l1", "accessors": ["c2"], "position": "top", "seriesType": "bar_stacked",
                       "showGridlines": False, "layerType": "data", "xAccessor": "c1", "splitAccessor": "c3"}]}
    return _lens("lens-r8-temps", "Mises en quarantaine dans le temps, par famille", DVQ, "lnsXY", cols, ["c3", "c1", "c2"], vis)


def recherche_quarantaines():
    src = {"query": {"query": "", "language": "kuery"}, "filter": [], "indexRefName": "kibanaSavedObjectMeta.searchSourceJSON.index"}
    return {"type": "search", "id": "search-r8-quarantaines", "attributes": {
        "title": "Dernières mises en quarantaine (explication SHAP)",
        "columns": ["order_id", "famille", "score", "decision", "version_modele", "motif"], "sort": [["@timestamp", "desc"]],
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps(src)}},
        "references": [{"name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern", "id": DVQ}]}


def tableau_de_bord(panneaux):
    panels, refs = [], []
    for i, (type_, id_, x, y, w, h) in enumerate(panneaux, start=1):
        p = f"p{i}"
        panels.append({"type": type_, "gridData": {"x": x, "y": y, "w": w, "h": h, "i": p}, "panelIndex": p,
                       "embeddableConfig": {"enhancements": {}}, "panelRefName": f"panel_{p}"})
        refs.append({"name": f"{p}:panel_{p}", "type": type_, "id": id_})
    return {"type": "dashboard", "id": "dash-olist-r8", "attributes": {
        "title": "Olist 360 — Qualité IA (R8)",
        "description": "Gardien qualité IA : commandes jugées, quarantaines par famille, décisions des analystes, versions du modèle",
        "panelsJSON": json.dumps(panels), "optionsJSON": json.dumps({"useMargins": True, "syncColors": False, "hidePanelTitles": False}),
        "timeRestore": True, "timeFrom": "now-24h", "timeTo": "now", "refreshInterval": {"pause": False, "value": 10000},
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps({"query": {"query": "", "language": "kuery"}, "filter": []})}},
        "references": refs}


def main() -> None:
    from elasticsearch import Elasticsearch
    es = Elasticsearch(ES_URL, request_timeout=30)
    with connexion() as cn:
        n = qualite_es.publier(es, cn)
    print(f"Elasticsearch : {n} documents R8 publiés ({qualite_es.INDEX_Q}, {qualite_es.INDEX_L})")

    somme_jugees = {"label": "Commandes jugées", "customLabel": True, "dataType": "number", "operationType": "sum",
                    "sourceField": "commandes_jugees", "isBucketed": False, "scale": "ratio",
                    "params": {"emptyAsNull": True, "format": {"id": "number", "params": {"decimals": 0}}}}
    objets = [
        {"type": "index-pattern", "id": DVQ, "attributes": {"title": qualite_es.INDEX_Q, "timeFieldName": "@timestamp",
                                                            "name": "Olist — quarantaine R8"}},
        {"type": "index-pattern", "id": DVL, "attributes": {"title": qualite_es.INDEX_L, "timeFieldName": "@timestamp",
                                                            "name": "Olist — lots jugés par R8"}},
        metrique("lens-r8-jugees", "Commandes jugées par le gardien", DVL, "sum", "commandes_jugees"),
        metrique("lens-r8-quarantaine", "Mises en quarantaine", DVQ),
        metrique("lens-r8-attente", "En attente de décision", DVQ, requete='decision : "En attente"'),
        metrique("lens-r8-erreurs", "Erreurs confirmées", DVQ, requete='decision : "ERREUR"'),
        dans_le_temps(),
        barres("lens-r8-famille", "Quarantaines par famille", DVQ, "famille", "Famille"),
        anneau("lens-r8-decisions", "Décisions des analystes", DVQ, "decision", "Décision"),
        barres("lens-r8-versions", "Commandes jugées par version du modèle", DVL, "version_modele", "Version",
               mesure=somme_jugees, type_serie="bar"),
        recherche_quarantaines(),
    ]
    objets.append(tableau_de_bord([
        ("lens", "lens-r8-jugees", 0, 0, 12, 7), ("lens", "lens-r8-quarantaine", 12, 0, 12, 7),
        ("lens", "lens-r8-attente", 24, 0, 12, 7), ("lens", "lens-r8-erreurs", 36, 0, 12, 7),
        ("lens", "lens-r8-temps", 0, 7, 32, 13), ("lens", "lens-r8-famille", 32, 7, 16, 13),
        ("lens", "lens-r8-decisions", 0, 20, 24, 13), ("lens", "lens-r8-versions", 24, 20, 24, 13),
        ("search", "search-r8-quarantaines", 0, 33, 48, 15)]))
    versions = {"lens": "8.9.0", "dashboard": "10.2.0", "index-pattern": "8.0.0", "search": "10.4.0"}
    for o in objets:
        o["coreMigrationVersion"], o["typeMigrationVersion"] = "8.8.0", versions[o["type"]]
    ndjson = "\n".join(json.dumps(o, ensure_ascii=False) for o in objets) + "\n"
    Path(__file__).with_name("olist360_kibana_qualite.ndjson").write_text(ndjson, encoding="utf-8")
    r = requests.post(f"{KIBANA}/api/saved_objects/_import?overwrite=true", headers={"kbn-xsrf": "true"},
                      files={"file": ("olist360_kibana_qualite.ndjson", ndjson.encode("utf-8"), "application/ndjson")}, timeout=60)
    print(r.status_code, json.dumps(r.json(), ensure_ascii=False)[:800])
    print(f"Tableau de bord : {KIBANA}/app/dashboards#/view/dash-olist-r8")


if __name__ == "__main__":
    main()

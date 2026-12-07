"""Crée le tableau de bord Kibana « Olist 360 — suivi en direct (Q8) » par l'API des objets enregistrés.

Panneaux : commandes de la dernière minute · CA du jour · commandes créées aujourd'hui · livraisons en retard
aujourd'hui · histogramme des événements par minute · dernières commandes livrées en retard · rejets par règle.
Plage « aujourd'hui », rafraîchissement automatique toutes les 5 secondes.
Écrit aussi elastic/olist360_kibana.ndjson (importable à la main : Gestion de la pile > Objets enregistrés).
Usage : python elastic/creer_dashboard.py
"""
from __future__ import annotations

import json
from pathlib import Path

import requests

KIBANA = "http://localhost:5601"
DV, DVR = "dv-olist-live", "dv-olist-rejets"


def metrique(id_, titre, operation, champ, requete, reduit=None, decimales=0):
    col = {"label": titre, "customLabel": True, "dataType": "number", "operationType": operation,
           "sourceField": champ, "isBucketed": False, "scale": "ratio",
           "params": {"emptyAsNull": False, "format": {"id": "number", "params": {"decimals": decimales}}}}
    if reduit:
        col["reducedTimeRange"] = reduit
    return {"type": "lens", "id": id_, "attributes": {
        "title": titre, "visualizationType": "lnsMetric",
        "state": {"datasourceStates": {"formBased": {"layers": {"l1": {"columns": {"c1": col}, "columnOrder": ["c1"],
                                                                         "incompleteColumns": {}}}}},
                  "visualization": {"layerId": "l1", "layerType": "data", "metricAccessor": "c1"},
                  "query": {"query": requete, "language": "kuery"}, "filters": [], "adHocDataViews": {}}},
        "references": [{"type": "index-pattern", "id": DV, "name": "indexpattern-datasource-layer-l1"}]}


def histogramme():
    cols = {
        "c1": {"label": "Minute", "dataType": "date", "operationType": "date_histogram", "sourceField": "@timestamp",
               "isBucketed": True, "scale": "interval", "params": {"interval": "1m", "includeEmptyRows": True, "dropPartials": False}},
        "c2": {"label": "Événements", "customLabel": True, "dataType": "number", "operationType": "count",
               "sourceField": "___records___", "isBucketed": False, "scale": "ratio", "params": {"emptyAsNull": True}},
        "c3": {"label": "Type d'événement", "customLabel": True, "dataType": "string", "operationType": "terms",
               "sourceField": "type_evenement", "isBucketed": True, "scale": "ordinal",
               "params": {"size": 3, "orderBy": {"type": "column", "columnId": "c2"}, "orderDirection": "desc",
                          "otherBucket": False, "missingBucket": False}}}
    return {"type": "lens", "id": "lens-commandes-minute", "attributes": {
        "title": "Commandes par minute (création / livraison)", "visualizationType": "lnsXY",
        "state": {"datasourceStates": {"formBased": {"layers": {"l1": {"columns": cols, "columnOrder": ["c3", "c1", "c2"],
                                                                         "incompleteColumns": {}}}}},
                  "visualization": {"legend": {"isVisible": True, "position": "right"}, "valueLabels": "hide",
                                    "preferredSeriesType": "bar_stacked",
                                    "layers": [{"layerId": "l1", "accessors": ["c2"], "position": "top", "seriesType": "bar_stacked",
                                                "showGridlines": False, "layerType": "data", "xAccessor": "c1", "splitAccessor": "c3"}]},
                  "query": {"query": "", "language": "kuery"}, "filters": [], "adHocDataViews": {}}},
        "references": [{"type": "index-pattern", "id": DV, "name": "indexpattern-datasource-layer-l1"}]}


def rejets_par_regle():
    cols = {
        "c1": {"label": "Règle", "customLabel": True, "dataType": "string", "operationType": "terms", "sourceField": "regle",
               "isBucketed": True, "scale": "ordinal",
               "params": {"size": 10, "orderBy": {"type": "alphabetical", "fallback": False}, "orderDirection": "asc",
                          "otherBucket": False, "missingBucket": False}},
        "c2": {"label": "Lignes rejetées", "customLabel": True, "dataType": "number", "operationType": "count",
               "sourceField": "___records___", "isBucketed": False, "scale": "ratio", "params": {"emptyAsNull": True}}}
    return {"type": "lens", "id": "lens-rejets-regle", "attributes": {
        "title": "Lignes rejetées par règle (R1 à R7)", "visualizationType": "lnsXY",
        "state": {"datasourceStates": {"formBased": {"layers": {"l1": {"columns": cols, "columnOrder": ["c1", "c2"],
                                                                         "incompleteColumns": {}}}}},
                  "visualization": {"legend": {"isVisible": False, "position": "right"}, "valueLabels": "show",
                                    "preferredSeriesType": "bar",
                                    "layers": [{"layerId": "l1", "accessors": ["c2"], "position": "top", "seriesType": "bar",
                                                "showGridlines": False, "layerType": "data", "xAccessor": "c1"}]},
                  "query": {"query": "", "language": "kuery"}, "filters": [], "adHocDataViews": {}}},
        "references": [{"type": "index-pattern", "id": DVR, "name": "indexpattern-datasource-layer-l1"}]}


def recherche_retards():
    src = {"query": {"query": 'en_retard : true and type_evenement : "livraison"', "language": "kuery"}, "filter": [],
           "indexRefName": "kibanaSavedObjectMeta.searchSourceJSON.index"}
    return {"type": "search", "id": "search-retards", "attributes": {
        "title": "Dernières commandes livrées en retard",
        "columns": ["order_id", "etat", "ville", "categorie", "jours_retard", "ca", "date_estimee", "date_livraison"],
        "sort": [["@timestamp", "desc"]],
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps(src)}},
        "references": [{"name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern", "id": DV}]}


def tableau_de_bord(panneaux):
    panels, refs = [], []
    for i, (type_, id_, x, y, w, h) in enumerate(panneaux, start=1):
        p = f"p{i}"
        panels.append({"type": type_, "gridData": {"x": x, "y": y, "w": w, "h": h, "i": p}, "panelIndex": p,
                       "embeddableConfig": {"enhancements": {}}, "panelRefName": f"panel_{p}"})
        refs.append({"name": f"{p}:panel_{p}", "type": type_, "id": id_})
    return {"type": "dashboard", "id": "dash-olist-q8", "attributes": {
        "title": "Olist 360 — suivi en direct (Q8)",
        "description": "Commandes par minute, CA du jour et dernières commandes en retard (flux S2 simulé)",
        "panelsJSON": json.dumps(panels), "optionsJSON": json.dumps({"useMargins": True, "syncColors": False, "hidePanelTitles": False}),
        "timeRestore": True, "timeFrom": "now/d", "timeTo": "now", "refreshInterval": {"pause": False, "value": 5000},
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps({"query": {"query": "", "language": "kuery"}, "filter": []})}},
        "references": refs}


def main() -> None:
    objets = [
        {"type": "index-pattern", "id": DV, "attributes": {"title": "olist-commandes-live", "timeFieldName": "@timestamp",
                                                           "name": "Olist — commandes (temps réel)"}},
        {"type": "index-pattern", "id": DVR, "attributes": {"title": "olist-rejets-live", "timeFieldName": "@timestamp",
                                                            "name": "Olist — rejets ETL (temps réel)"}},
        metrique("lens-cmd-minute", "Commandes créées (dernière minute)", "count", "___records___",
                 'type_evenement : "creation"', reduit="1m"),
        metrique("lens-ca-jour", "CA du jour (BRL)", "sum", "ca", 'type_evenement : "creation"', decimales=2),
        metrique("lens-cmd-jour", "Commandes créées aujourd'hui", "count", "___records___", 'type_evenement : "creation"'),
        metrique("lens-retards-jour", "Livraisons en retard aujourd'hui", "count", "___records___",
                 'type_evenement : "livraison" and en_retard : true'),
        histogramme(), rejets_par_regle(), recherche_retards(),
    ]
    objets.append(tableau_de_bord([
        ("lens", "lens-cmd-minute", 0, 0, 12, 7), ("lens", "lens-ca-jour", 12, 0, 12, 7),
        ("lens", "lens-cmd-jour", 24, 0, 12, 7), ("lens", "lens-retards-jour", 36, 0, 12, 7),
        ("lens", "lens-commandes-minute", 0, 7, 32, 13), ("lens", "lens-rejets-regle", 32, 7, 16, 13),
        ("search", "search-retards", 0, 20, 48, 15)]))
    # versions de migration courantes de Kibana 8.15 (sans elles, Kibana tente de migrer depuis d'anciens formats)
    versions = {"lens": "8.9.0", "dashboard": "10.2.0", "index-pattern": "8.0.0", "search": "10.4.0"}
    for o in objets:
        o["coreMigrationVersion"], o["typeMigrationVersion"] = "8.8.0", versions[o["type"]]
    ndjson ="\n".join(json.dumps(o, ensure_ascii=False) for o in objets) + "\n"
    Path(__file__).with_name("olist360_kibana.ndjson").write_text(ndjson, encoding="utf-8")
    r = requests.post(f"{KIBANA}/api/saved_objects/_import?overwrite=true", headers={"kbn-xsrf": "true"},
                      files={"file": ("olist360_kibana.ndjson", ndjson.encode("utf-8"), "application/ndjson")}, timeout=60)
    print(r.status_code, json.dumps(r.json(), ensure_ascii=False)[:800])
    print(f"Tableau de bord : {KIBANA}/app/dashboards#/view/dash-olist-q8")


if __name__ == "__main__":
    main()

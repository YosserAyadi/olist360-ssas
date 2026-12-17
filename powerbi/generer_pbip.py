"""Génère le projet Power BI powerbi/Olist360.pbip : connexion en direct au cube MOLAP Olist360 (localhost\\SQL2025MD),
une page par question Q1 à Q7. Usage : python powerbi/generer_pbip.py   puis ouvrir Olist360.pbip dans Power BI Desktop."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

ICI = Path(__file__).parent
REP = ICI / "Olist360.Report"


def col(ent, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": ent}}, "Property": prop}}


def mes(ent, prop):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": ent}}, "Property": prop}}


def _src(expr, alias):
    e = json.loads(json.dumps(expr))
    k = next(iter(e))
    e[k]["Expression"] = {"SourceRef": {"Source": alias[e[k]["Expression"]["SourceRef"]["Entity"]]}}
    return e


def requete(champs, tri=None, top=None):
    ents = []
    for _, e in champs + ([(None, tri[0])] if tri else []):
        n = e[next(iter(e))]["Expression"]["SourceRef"]["Entity"]
        if n not in ents:
            ents.append(n)
    alias = {n: f"t{i}" for i, n in enumerate(ents)}
    q = {"Version": 2, "From": [{"Name": alias[n], "Entity": n, "Type": 0} for n in ents],
         "Select": [dict(_src(e, alias), Name=ref(e)) for _, e in champs]}
    if tri:
        q["OrderBy"] = [{"Direction": 2 if tri[1] == "desc" else 1, "Expression": _src(tri[0], alias)}]
    return q


def ref(e):
    k = next(iter(e))
    return f'{e[k]["Expression"]["SourceRef"]["Entity"]}.{e[k]["Property"]}'


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def filtre_topn(colonne, mesure, n):
    ce, me = colonne[next(iter(colonne))], mesure[next(iter(mesure))]
    cent, ment = ce["Expression"]["SourceRef"]["Entity"], me["Expression"]["SourceRef"]["Entity"]
    sub = {"Version": 2, "From": [{"Name": "c", "Entity": cent, "Type": 0}] + ([{"Name": "m", "Entity": ment, "Type": 0}] if ment != cent else []),
           "Select": [{"Column": {"Expression": {"SourceRef": {"Source": "c"}}, "Property": ce["Property"]}, "Name": "field"}],
           "OrderBy": [{"Direction": 2, "Expression": {"Measure": {"Expression": {"SourceRef": {"Source": "m" if ment != cent else "c"}},
                                                                    "Property": me["Property"]}}}], "Top": n}
    return {"name": uuid.uuid4().hex[:20], "expression": colonne, "type": "TopN", "howCreated": 1,
            "filter": {"Version": 2, "From": [{"Name": "subquery", "Expression": {"Subquery": {"Query": sub}}, "Type": 2},
                                              {"Name": "c", "Entity": cent, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "c"}},
                                                                                    "Property": ce["Property"]}}],
                                                       "Table": {"SourceRef": {"Source": "subquery"}}}}}]}}


def filtre_min(mesure, valeur):
    me = mesure[next(iter(mesure))]
    ent = me["Expression"]["SourceRef"]["Entity"]
    return {"name": uuid.uuid4().hex[:20], "expression": mesure, "type": "Advanced", "howCreated": 1,
            "filter": {"Version": 2, "From": [{"Name": "m", "Entity": ent, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {"ComparisonKind": 2,
                                  "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": me["Property"]}},
                                  "Right": {"Literal": {"Value": f"{valeur}L"}}}}}]}}


def visuel(type_, x, y, w, h, roles, titre, tri=None, filtres=(), extra=None):
    champs = [(r, e) for r, es in roles.items() for e in es]
    sv = {"visualType": type_, "projections": {r: [{"queryRef": ref(e)} for e in es] for r, es in roles.items()},
          "prototypeQuery": requete(champs, tri), "drillFilterOtherVisuals": True,
          "vcObjects": {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{titre}'"), "fontSize": lit("12D")}}]}}
    if extra:
        sv["objects"] = extra
    cfg = {"name": uuid.uuid4().hex[:20], "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": 0, "width": w, "height": h}}],
           "singleVisual": sv}
    return {"x": x, "y": y, "z": 0, "width": w, "height": h, "config": json.dumps(cfg, ensure_ascii=False),
            "filters": json.dumps(list(filtres), ensure_ascii=False)}


def texte(x, y, w, h, t):
    cfg = {"name": uuid.uuid4().hex[:20], "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": 0, "width": w, "height": h}}],
           "singleVisual": {"visualType": "textbox", "drillFilterOtherVisuals": True, "objects": {"general": [{"properties": {"paragraphs": [
               {"textRuns": [{"value": t, "textStyle": {"fontSize": "16pt", "fontWeight": "bold", "color": "#1F4E9A"}}]}]}}]}}}
    return {"x": x, "y": y, "z": 0, "width": w, "height": h, "config": json.dumps(cfg, ensure_ascii=False), "filters": "[]"}


# champs du cube
MOIS, ANNEE = col("Temps", "Mois"), col("Temps", "Année")
CAT, PROD = col("Produit", "Catégorie"), col("Produit", "Produit")
ETAT, VEND = col("Géographie", "État"), col("Vendeur", "Vendeur")
TPAIE, TR, TP = col("Paiement", "Type de paiement"), col("Profil Livraison", "Tranche de retard"), col("Profil Livraison", "Tranche de pluie")
CA, CAEUR, NART = mes("Ventes", "CA"), mes("Ventes", "CA EUR"), mes("Ventes", "Nb articles")
TAUX, RMOY, DMOY = mes("Livraison", "Taux de retard"), mes("Livraison", "Retard moyen (j)"), mes("Livraison", "Délai moyen (j)")
NOTE, NLIV, PLUIE = mes("Livraison", "Note moyenne"), mes("Livraison", "Nb livraisons"), mes("Livraison", "Pluie moyenne (mm)")
VAL, NPAI, ECH = (mes("Paiement (Measures)", n) for n in ("Valeur payée", "Nb paiements", "Échéances moyennes"))

PAGES = [
    ("Q1 Ventes", "Q1 — Évolution du CA par mois et par catégorie", [
        visuel("card", 20, 70, 300, 120, {"Values": [CA]}, "CA total (BRL)"),
        visuel("card", 20, 200, 300, 120, {"Values": [CAEUR]}, "CA total (EUR, taux du jour)"),
        visuel("card", 20, 330, 300, 120, {"Values": [NART]}, "Articles vendus"),
        visuel("lineChart", 340, 70, 920, 300, {"Category": [MOIS], "Y": [CA]}, "CA par mois"),
        visuel("clusteredBarChart", 340, 380, 920, 330, {"Category": [CAT], "Y": [CA], "Series": [ANNEE]},
               "Top 10 des catégories par CA et par année", tri=(CA, "desc"), filtres=[filtre_topn(CAT, CA, 10)]),
    ]),
    ("Q2 États", "Q2 — Catégories et produits dominants selon l'État du client", [
        visuel("slicer", 20, 70, 260, 640, {"Values": [ETAT]}, "État du client"),
        visuel("clusteredBarChart", 300, 70, 470, 640, {"Category": [CAT], "Y": [CA]}, "Top 10 catégories (État choisi)",
               tri=(CA, "desc"), filtres=[filtre_topn(CAT, CA, 10)]),
        visuel("tableEx", 790, 70, 470, 640, {"Values": [PROD, CA]}, "Top 10 produits (État choisi)",
               tri=(CA, "desc"), filtres=[filtre_topn(PROD, CA, 10)]),
    ]),
    ("Q3 Livraison", "Q3 — Délai moyen et taux de retard par État et par vendeur", [
        visuel("clusteredBarChart", 20, 70, 600, 640, {"Category": [ETAT], "Y": [TAUX]}, "Taux de retard par État", tri=(TAUX, "desc")),
        visuel("card", 640, 70, 300, 110, {"Values": [DMOY]}, "Délai moyen (jours)"),
        visuel("card", 960, 70, 300, 110, {"Values": [TAUX]}, "Taux de retard"),
        visuel("tableEx", 640, 200, 620, 510, {"Values": [VEND, NLIV, DMOY, TAUX]},
               "Vendeurs les plus en retard (au moins 100 livraisons)", tri=(TAUX, "desc"), filtres=[filtre_min(NLIV, 100)]),
    ]),
    ("Q4 Satisfaction", "Q4 — La note baisse-t-elle quand le retard augmente ?", [
        visuel("clusteredColumnChart", 20, 70, 820, 640, {"Category": [TR], "Y": [NOTE]}, "Note moyenne par tranche de retard"),
        visuel("tableEx", 860, 70, 400, 640, {"Values": [TR, NLIV, NOTE]}, "Détail"),
    ]),
    ("Q5 Paiement", "Q5 — Modes de paiement et échéances", [
        visuel("donutChart", 20, 70, 600, 640, {"Category": [TPAIE], "Y": [VAL]}, "Valeur payée par mode de paiement"),
        visuel("tableEx", 640, 70, 620, 640, {"Values": [TPAIE, NPAI, VAL, ECH]}, "Paiements et échéances moyennes", tri=(VAL, "desc")),
    ]),
    ("Q6 Vendeurs", "Q6 — Vendeurs les plus performants (CA, retard, note)", [
        visuel("tableEx", 20, 70, 1240, 360, {"Values": [VEND, CA, NART, TAUX, RMOY, NOTE]}, "Top 10 des vendeurs par CA",
               tri=(CA, "desc"), filtres=[filtre_topn(VEND, CA, 10)]),
        visuel("clusteredBarChart", 20, 440, 1240, 270, {"Category": [VEND], "Y": [CA]}, "CA des 10 premiers vendeurs",
               tri=(CA, "desc"), filtres=[filtre_topn(VEND, CA, 10)]),
    ]),
    ("Q7 Météo", "Q7 — Les précipitations influencent-elles les retards ?", [
        visuel("clusteredColumnChart", 20, 70, 620, 640, {"Category": [TP], "Y": [TAUX]}, "Taux de retard par tranche de pluie"),
        visuel("tableEx", 660, 70, 600, 640, {"Values": [TP, NLIV, PLUIE, TAUX, RMOY]}, "Détail par tranche de pluie"),
    ]),
]


def main():
    sections = []
    for i, (nom, titre, visuels) in enumerate(PAGES):
        sections.append({"name": f"Section{i + 1}", "displayName": nom, "displayOption": 1, "width": 1280, "height": 720,
                         "ordinal": i, "config": "{}", "filters": "[]",
                         "visualContainers": [texte(20, 10, 1240, 50, titre)] + visuels})
    rapport = {"config": json.dumps({"version": "5.43", "themeCollection": {"baseTheme": {"name": "CY24SU10", "version": "5.61", "type": 2}},
                                     "activeSectionIndex": 0}),
               "layoutOptimization": 0, "resourcePackages": [], "sections": sections}
    REP.mkdir(exist_ok=True)
    (REP / "report.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=1), encoding="utf-8")
    # format PBIR 1.0 : seul format accepté par Power BI Desktop pour une connexion en direct à SSAS dans un .pbip
    (REP / "definition.pbir").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/1.0.0/schema.json",
        "version": "1.0", "datasetReference": {"byPath": None, "byConnection": {
        "connectionString": "Data Source=localhost\\SQL2025MD;Initial Catalog=Olist360;Cube=Olist360",
        "pbiServiceModelId": None, "pbiModelVirtualServerName": "sobe_wowvirtualserver", "pbiModelDatabaseName": "Olist360",
        "name": "EntityDataSource", "connectionType": "analysisServicesDatabaseLive"}}}, indent=2), encoding="utf-8")
    (REP / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": "Olist360"},
        "config": {"version": "2.0", "logicalId": "6f1c2a3e-0b7d-4a51-9a59-3c8e1f2d4b60"}}, indent=2), encoding="utf-8")
    (ICI / "Olist360.pbip").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": "Olist360.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2),
        encoding="utf-8")
    print(f"{len(PAGES)} pages -> {ICI / 'Olist360.pbip'}")


if __name__ == "__main__":
    main()

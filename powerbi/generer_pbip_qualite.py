"""Génère le projet Power BI powerbi/Olist360_Qualite.pbip : qualité des données de l'ETL et gardien IA (R8).

Contrairement à Olist360.pbip (connexion en direct au cube), ce rapport IMPORTE des tables de suivi de SQL Server
(Olist360DW) dans son propre modèle sémantique :
  Lots R8      ← etl.r8_lots         (commandes jugées / mises en quarantaine par lot, version du modèle)
  Quarantaine  ← etl.quarantaine     (score, famille, motif SHAP, décision de l'analyste)
  Journal      ← etl.journal_lots    (contrôle de bouclage : lues = chargées + rejetées + doublons + quarantaine)
  Rejets       ← etl.rejets          (lignes rejetées par les règles R1 à R7)
Deux pages : « Qualité IA (R8) » et « Contrôles ETL (R1-R8) ».

Usage : python powerbi/generer_pbip_qualite.py   puis ouvrir Olist360_Qualite.pbip dans Power BI Desktop
        et cliquer sur Actualiser (les tables sont vides tant qu'elles n'ont pas été chargées).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from generer_pbip import col, lit, mes, texte
from generer_pbip import visuel as _visuel


def visuel(type_, *args, **kw):
    """Comme generer_pbip.visuel ; une carte n'affiche pas en plus le nom de la mesure sous la valeur (déjà en titre)."""
    if type_ == "card":
        kw.setdefault("extra", {"labels": [{"properties": {"fontSize": lit("28D")}}],
                                "categoryLabels": [{"properties": {"show": lit("false")}}]})
    return _visuel(type_, *args, **kw)

ICI = Path(__file__).parent
NOM = "Olist360_Qualite"
REP, MOD = ICI / f"{NOM}.Report", ICI / f"{NOM}.SemanticModel"
SERVEUR = os.environ.get("OLIST_SQL_PBI", r"localhost\SQL2025")
BASE = "Olist360DW"

# --------------------------------------------------------------------------------------------------------------
# Modèle sémantique (TMSL, model.bim) : tables importées par Power Query (M) et mesures DAX
# --------------------------------------------------------------------------------------------------------------
TYPES = {"s": "string", "i": "int64", "d": "double", "t": "dateTime", "b": "boolean"}


def table(nom, schema, objet, colonnes, mesures, etapes=()):
    """colonnes : [(colonne SQL, type, nom affiché)] ; mesures : [(nom, DAX, format)]."""
    m = ["let",
         f'    Source = Sql.Database("{SERVEUR}", "{BASE}"),',
         f'    T = Source{{[Schema="{schema}",Item="{objet}"]}}[Data],',
         f'    S = Table.SelectColumns(T, {{{", ".join(json.dumps(c, ensure_ascii=False) for c, _, _ in colonnes)}}}),']
    precedent = "S"
    for i, e in enumerate(etapes):
        m.append(f"    E{i} = {e.replace('{prec}', precedent)},")
        precedent = f"E{i}"
    m.append(f'    R = Table.RenameColumns({precedent}, {{{", ".join("{" + json.dumps(c, ensure_ascii=False) + ", " + json.dumps(a, ensure_ascii=False) + "}" for c, _, a in colonnes)}}})')
    m.append("in")
    m.append("    R")
    return {"name": nom,
            "columns": [{"name": a, "dataType": TYPES[t], "sourceColumn": a, "summarizeBy": "none"} for _, t, a in colonnes],
            "partitions": [{"name": nom, "mode": "import", "source": {"type": "m", "expression": m}}],
            "measures": [{"name": n, "expression": dax, **({"formatString": f} if f else {})} for n, dax, f in mesures]}


ENTIER, POURCENT, DEC = "#,0", "0.00%", "0.000"
TABLES = [
    table("Lots R8", "etl", "r8_lots",
          [("batch_id", "s", "Lot"), ("horodatage", "t", "Horodatage"), ("commandes", "i", "Commandes du lot"),
           ("commandes_jugees", "i", "Commandes jugées (lot)"), ("en_quarantaine", "i", "En quarantaine (lot)"),
           ("version_modele", "s", "Version du modèle"), ("seuil", "d", "Seuil")],
          [("Commandes jugées", "SUM('Lots R8'[Commandes jugées (lot)])", ENTIER),
           ("Commandes en quarantaine", "SUM('Lots R8'[En quarantaine (lot)])", ENTIER),
           ("Taux de quarantaine", "DIVIDE([Commandes en quarantaine], [Commandes jugées])", POURCENT),
           ("Lots jugés", "COUNTROWS('Lots R8')", ENTIER)]),
    table("Quarantaine", "etl", "quarantaine",
          [("quarantaine_id", "i", "Id"), ("horodatage", "t", "Horodatage"), ("batch_id", "s", "Lot"),
           ("order_id", "s", "Commande"), ("score_anomalie", "d", "Score"), ("famille", "s", "Famille"),
           ("motif", "s", "Motif"), ("version_modele", "s", "Version du modèle"), ("decision", "s", "Décision"),
           ("libere_le", "t", "Libérée le")],
          [("Quarantaines", "COUNTROWS('Quarantaine')", ENTIER),
           ("En attente de décision", "CALCULATE([Quarantaines], 'Quarantaine'[Décision] = \"En attente\")", ENTIER),
           ("Erreurs confirmées", "CALCULATE([Quarantaines], 'Quarantaine'[Décision] = \"ERREUR\")", ENTIER),
           ("Jugées normales", "CALCULATE([Quarantaines], 'Quarantaine'[Décision] = \"NORMALE\")", ENTIER),
           ("Part d'erreurs confirmées", "DIVIDE([Erreurs confirmées], [Erreurs confirmées] + [Jugées normales])", POURCENT),
           ("Score moyen", "AVERAGE('Quarantaine'[Score])", DEC)],
          etapes=['Table.ReplaceValue({prec}, null, "En attente", Replacer.ReplaceValue, {"decision"})']),
    table("Journal", "etl", "journal_lots",
          [("batch_id", "s", "Lot"), ("source", "s", "Source"), ("debut", "t", "Début"), ("statut", "s", "Statut"),
           ("lignes_lues", "i", "Lues"), ("lignes_chargees", "i", "Chargées"), ("lignes_rejetees", "i", "Rejetées"),
           ("doublons_ecartes", "i", "Doublons"), ("lignes_quarantaine", "i", "Quarantaine R8"), ("controle_ok", "b", "Contrôle OK")],
          [("Lignes lues", "SUM('Journal'[Lues])", ENTIER), ("Lignes chargées", "SUM('Journal'[Chargées])", ENTIER),
           ("Lignes rejetées (R2-R7)", "SUM('Journal'[Rejetées])", ENTIER), ("Doublons écartés (R1)", "SUM('Journal'[Doublons])", ENTIER),
           ("Lignes en quarantaine (R8)", "SUM('Journal'[Quarantaine R8])", ENTIER),
           ("Lots", "COUNTROWS('Journal')", ENTIER),
           ("Lots au bouclage correct", "DIVIDE(CALCULATE([Lots], 'Journal'[Contrôle OK] = TRUE()), "
                                        "CALCULATE([Lots], NOT ISBLANK('Journal'[Contrôle OK])))", POURCENT)],
          etapes=['Table.ReplaceValue({prec}, null, 0, Replacer.ReplaceValue, {"lignes_quarantaine"})']),
    table("Rejets", "etl", "rejets",
          [("rejet_id", "i", "Id"), ("batch_id", "s", "Lot"), ("source", "s", "Source"), ("regle", "s", "Règle"),
           ("motif", "s", "Motif"), ("horodatage", "t", "Horodatage")],
          [("Lignes rejetées", "COUNTROWS('Rejets')", ENTIER)]),
]
RELATIONS = [{"name": "Quarantaine_Lot", "fromTable": "Quarantaine", "fromColumn": "Lot", "toTable": "Lots R8", "toColumn": "Lot",
              "crossFilteringBehavior": "oneDirection"}]


def modele():
    return {"compatibilityLevel": 1567, "model": {
        "culture": "fr-FR", "defaultPowerBIDataSourceVersion": "powerBI_V3", "sourceQueryCulture": "fr-FR",
        "dataAccessOptions": {"legacyRedirects": True, "returnErrorValuesAsNull": True},
        "tables": TABLES, "relationships": RELATIONS,
        "annotations": [{"name": "PBI_QueryOrder", "value": json.dumps([t["name"] for t in TABLES], ensure_ascii=False)},
                        {"name": "__PBI_TimeIntelligenceEnabled", "value": "0"}]}}


# --------------------------------------------------------------------------------------------------------------
# Rapport : deux pages
# --------------------------------------------------------------------------------------------------------------
L, Q, J, R = "Lots R8", "Quarantaine", "Journal", "Rejets"
PAGES = [
    ("Qualité IA (R8)", "Gardien qualité IA (R8) — commandes jugées, quarantaine et décisions des analystes", [
        visuel("card", 20, 70, 300, 110, {"Values": [mes(L, "Commandes jugées")]}, "Commandes jugées"),
        visuel("card", 330, 70, 300, 110, {"Values": [mes(L, "Taux de quarantaine")]}, "Taux de quarantaine"),
        visuel("card", 640, 70, 300, 110, {"Values": [mes(Q, "En attente de décision")]}, "En attente de décision"),
        visuel("card", 950, 70, 310, 110, {"Values": [mes(Q, "Part d'erreurs confirmées")]}, "Part d'erreurs confirmées"),
        visuel("clusteredColumnChart", 20, 190, 410, 250, {"Category": [col(Q, "Famille")], "Y": [mes(Q, "Quarantaines")]},
               "Quarantaines par famille", tri=(mes(Q, "Quarantaines"), "desc")),
        visuel("donutChart", 440, 190, 400, 250, {"Category": [col(Q, "Décision")], "Y": [mes(Q, "Quarantaines")]},
               "Décisions des analystes"),
        visuel("clusteredColumnChart", 850, 190, 410, 250,
               {"Category": [col(L, "Version du modèle")], "Y": [mes(L, "Taux de quarantaine")]}, "Taux de quarantaine par version"),
        visuel("tableEx", 20, 450, 1240, 260,
               {"Values": [col(Q, "Horodatage"), col(Q, "Commande"), col(Q, "Famille"), col(Q, "Score"),
                           col(Q, "Décision"), col(Q, "Version du modèle"), col(Q, "Motif")]},
               "Commandes en quarantaine et explication", tri=(col(Q, "Horodatage"), "desc")),
    ]),
    ("Contrôles ETL (R1-R8)", "Contrôles de l'ETL — rejets R1 à R7, quarantaine R8 et contrôle de bouclage", [
        visuel("card", 20, 70, 240, 110, {"Values": [mes(J, "Lignes lues")]}, "Lignes lues"),
        visuel("card", 270, 70, 240, 110, {"Values": [mes(J, "Lignes chargées")]}, "Lignes chargées"),
        visuel("card", 520, 70, 240, 110, {"Values": [mes(J, "Lignes rejetées (R2-R7)")]}, "Rejetées (R2-R7)"),
        visuel("card", 770, 70, 240, 110, {"Values": [mes(J, "Lignes en quarantaine (R8)")]}, "En quarantaine (R8)"),
        visuel("card", 1020, 70, 240, 110, {"Values": [mes(J, "Lots au bouclage correct")]}, "Lots au bouclage correct"),
        visuel("clusteredBarChart", 20, 190, 500, 520, {"Category": [col(R, "Règle")], "Y": [mes(R, "Lignes rejetées")]},
               "Lignes rejetées par règle", tri=(mes(R, "Lignes rejetées"), "desc")),
        visuel("tableEx", 530, 190, 730, 520,
               {"Values": [col(J, "Début"), col(J, "Lot"), col(J, "Statut"), col(J, "Lues"), col(J, "Chargées"),
                           col(J, "Rejetées"), col(J, "Doublons"), col(J, "Quarantaine R8"), col(J, "Contrôle OK")]},
               "Journal des lots : lues = chargées + rejetées + doublons + quarantaine", tri=(col(J, "Début"), "desc")),
    ]),
]


def main():
    MOD.mkdir(exist_ok=True)
    (MOD / "model.bim").write_text(json.dumps(modele(), ensure_ascii=False, indent=1), encoding="utf-8")
    (MOD / "definition.pbism").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "1.0", "settings": {}}, indent=2), encoding="utf-8")
    (MOD / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NOM},
        "config": {"version": "2.0", "logicalId": "2b7e4c1d-8a3f-4e62-9d15-7c0a6b5e3f21"}}, indent=2), encoding="utf-8")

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
    (REP / "definition.pbir").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/1.0.0/schema.json",
        "version": "1.0", "datasetReference": {"byPath": {"path": f"../{NOM}.SemanticModel"}, "byConnection": None}}, indent=2),
        encoding="utf-8")
    (REP / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": NOM},
        "config": {"version": "2.0", "logicalId": "9c4d6e2a-1f3b-4a7c-8e5d-0b2f6a9c1d43"}}, indent=2), encoding="utf-8")
    (ICI / f"{NOM}.pbip").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NOM}.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2),
        encoding="utf-8")
    print(f"{len(TABLES)} tables, {len(PAGES)} pages -> {ICI / (NOM + '.pbip')}")
    print("Ouvrir dans Power BI Desktop puis Accueil > Actualiser pour charger les données de", SERVEUR, BASE)


if __name__ == "__main__":
    main()

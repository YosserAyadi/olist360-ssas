"""R8 — Évaluation du gardien qualité IA dans le flux temps réel (vérité terrain du simulateur).

1. python scripts\\simulateur.py --taux-r8 0.05 --fichiers 40 --cadence 15     (le listener doit tourner)
2. python ml\\evaluer_flux.py [--depuis "2026-12-17 18:00"]

Compare les erreurs injectées (data/verite_r8.csv) avec etl.quarantaine pour les lots traités :
  * taux de détection par type d'erreur (une erreur = une commande d'un fichier, clé batch_id + order_id) ;
  * fausses alertes = commandes saines mises en quarantaine / commandes saines jugées (etl.r8_lots) ;
  * erreurs injectées rejetées par R1-R7 (attendu : 0, les erreurs R8 respectent toutes les règles).
Écrit ml/sorties/evaluation_flux.csv et journalise les métriques dans MLflow (run « <version> - flux »).
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "scripts"))
sys.path.insert(0, str(RACINE / "ml"))
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

from commun import DATA, connexion   # noqa: E402
import suivi_mlflow                  # noqa: E402

LIBELLES = {"prix_x100": "Prix ×100", "prix_x100_paiement_ajuste": "Prix ×100 (paiement ajusté)",
            "prix_div100": "Prix ÷100", "frais_x15": "Frais de port ×15", "paiement_x3": "Paiement incohérent",
            "delai_impossible": "Délai impossible"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--depuis", help="ne compter que les erreurs injectées depuis cette date (AAAA-MM-JJ HH:MM)")
    a = ap.parse_args()

    chemin = DATA / "verite_r8.csv"
    if not chemin.exists():
        print("Aucune vérité terrain : lancer d'abord scripts\\simulateur.py --taux-r8 0.05 (avec le listener).")
        return 1
    v = pd.read_csv(chemin, sep=";", parse_dates=["horodatage"])
    if a.depuis:
        v = v[v.horodatage >= pd.Timestamp(a.depuis)]
    v["batch_id"] = ("S2-" + v.fichier.str.replace(".json", "", regex=False)).str[:40]
    debut = v.horodatage.min()

    with connexion() as cn:
        lots = pd.read_sql("SELECT batch_id, commandes_jugees, en_quarantaine, version_modele FROM etl.r8_lots "
                           "WHERE horodatage >= ?", cn, params=[debut.to_pydatetime()])
        q = pd.read_sql("SELECT batch_id, order_id, famille, score_anomalie FROM etl.quarantaine WHERE horodatage >= ?",
                        cn, params=[debut.to_pydatetime()])
        rej = pd.read_sql("SELECT DISTINCT batch_id, LEFT(cle, CHARINDEX('#', cle + '#') - 1) AS order_id FROM etl.rejets "
                          "WHERE horodatage >= ?", cn, params=[debut.to_pydatetime()])

    v = v[v.batch_id.isin(lots.batch_id)]                    # seulement les fichiers déjà traités par le listener
    if v.empty:
        print("Aucun fichier avec erreurs injectées n'a encore été traité (le listener tourne-t-il ?).")
        return 1
    v["detectee"] = v.set_index(["batch_id", "order_id"]).index.isin(q.set_index(["batch_id", "order_id"]).index)
    v["rejetee_r1_r7"] = v.set_index(["batch_id", "order_id"]).index.isin(rej.set_index(["batch_id", "order_id"]).index)

    tableau = (v.groupby("type_erreur").agg(injectees=("order_id", "size"), detectees=("detectee", "sum"),
                                            rejetees_R1_R7=("rejetee_r1_r7", "sum"))
                .reindex([t for t in LIBELLES if t in set(v.type_erreur)]))
    tableau["taux_detection"] = tableau.detectees / tableau.injectees
    tableau.index = tableau.index.map(LIBELLES)

    jugees = int(lots.commandes_jugees.sum())
    en_q = int(lots.en_quarantaine.sum())
    vraies = int(v.detectee.sum())
    saines = max(jugees - len(v), 1)
    fausses = max(en_q - vraies, 0)
    versions = ", ".join(sorted(lots.version_modele.unique()))

    print(f"Flux évalué : {len(lots)} lots, {jugees} commandes jugées par {versions}, {len(v)} erreurs injectées\n")
    with pd.option_context("display.width", 160):
        print(tableau.assign(taux_detection=tableau.taux_detection.map("{:.0%}".format)).to_string())
    total = vraies / len(v)
    print(f"\nDétection globale : {vraies}/{len(v)} = {total:.0%}")
    print(f"Fausses alertes   : {fausses}/{saines} commandes saines = {fausses / saines:.2%}")
    if tableau.rejetees_R1_R7.sum():
        print(f"(dont {int(tableau.rejetees_R1_R7.sum())} erreurs injectées déjà rejetées par R1-R7)")

    sortie = RACINE / "ml" / "sorties" / "evaluation_flux.csv"
    tableau.to_csv(sortie, sep=";", encoding="utf-8-sig")
    print(f"\n{sortie.relative_to(RACINE)} écrit.")

    metriques = {"flux/detection_globale": total, "flux/fausses_alertes": fausses / saines,
                 "flux/commandes_jugees": jugees, "flux/erreurs_injectees": len(v)}
    metriques.update({"flux/detection/" + k: float(r.taux_detection) for k, r in tableau.iterrows()})
    suivi_mlflow.journaliser(f"{versions} - flux", {"version": versions, "lots": len(lots), "depuis": str(debut)},
                             metriques, {"version": versions, "type": "evaluation_flux"}, [sortie])
    return 0


if __name__ == "__main__":
    sys.exit(main())

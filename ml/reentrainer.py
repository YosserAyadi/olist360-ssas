"""R8 — Ré-entraînement du gardien qualité IA à partir de l'entrepôt ET des décisions des analystes.

  python ml/reentrainer.py                 entraîne vN+1, le compare au modèle actif, le promeut s'il fait au moins aussi bien
  python ml/reentrainer.py --sans-promotion
  python ml/reentrainer.py --forcer        promeut même si les critères ne sont pas remplis
  python ml/reentrainer.py --source csv    (sans SQL Server : historique data/export, pas de décisions)

Ce qui change par rapport à la v1 (notebook) :
  * décisions NORMALE (etl.quarantaine) : ces commandes sont ajoutées à l'apprentissage, répliquées POIDS_NORMALE fois,
    et élargissent l'enveloppe : le gardien apprend que ce profil est légitime et cesse de le signaler ;
  * décisions ERREUR : exclues de l'apprentissage et utilisées comme exemples d'erreurs confirmées (rappel mesuré) ;
  * mémoire des décisions : une commande très proche (écart moyen <= RAYON_MEMOIRE MAD) d'un cas jugé NORMALE n'est plus
    mise en quarantaine ; très proche d'un cas jugé ERREUR, elle l'est même sous le seuil ;
  * comparaison avec le modèle actif sur le même échantillon test et les mêmes erreurs injectées ;
  * promotion automatique (ml/modeles/actif.txt) si : fausses alertes <= max(1,5 %, actif + 0,2 pt)
    et détection moyenne >= actif - 2 pts ; suivi de chaque version dans MLflow (ml/suivi_mlflow.py).
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "scripts"))
sys.path.insert(0, str(RACINE / "ml"))
import gardien_ia as g          # noqa: E402  (mêmes variables que le gardien en production)
import suivi_mlflow             # noqa: E402

warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")
warnings.filterwarnings("ignore", category=UserWarning, module="sklearn")

GRAINE, PART_QUARANTAINE, POIDS_NORMALE, RAYON_MEMOIRE = 42, 0.01, 20, 0.5
FAMILLES = {
    "montants":   ["nb_articles", "log_montant", "z_prix_max", "z_frais_max", "log_ratio_frais_prix",
                   "log_ratio_paye_attendu", "nb_paiements", "nb_echeances_max"],
    "logistique": ["delai_approbation_h", "delai_transport_j", "delai_total_j", "distance_km", "log_vitesse"],
}
VARIABLES = [v for vs in FAMILLES.values() for v in vs]
TYPES = ["Prix ×100", "Prix ×100 (paiement ajusté)", "Prix ÷100", "Frais de port ×15",
         "Frais de port ×15 (paiement ajusté)", "Paiement incohérent", "Délai impossible"]

SQL_ARTICLES = """
SELECT v.order_id, p.categorie, v.ca AS prix, v.frais_port, ve.etat AS etat_vendeur, g.etat AS etat_client
FROM dw.F_Ventes v
LEFT JOIN dw.D_Produit p    ON p.produit_sk = v.produit_sk
LEFT JOIN dw.D_Vendeur ve   ON ve.vendeur_sk = v.vendeur_sk
LEFT JOIN dw.D_Geographie g ON g.geo_sk = v.geo_sk
WHERE v.batch_id NOT LIKE 'S2-%'"""
SQL_PAIEMENTS = """
SELECT order_id, SUM(valeur_payee) AS paye_total, COUNT(*) AS nb_paiements, MAX(nb_echeances) AS nb_echeances_max
FROM dw.F_Paiement WHERE batch_id NOT LIKE 'S2-%' GROUP BY order_id"""
SQL_LIVRAISON = """
SELECT order_id, MAX(delai_approbation_h) AS delai_approbation_h, MAX(delai_transport) AS delai_transport_j,
       MAX(delai_total) AS delai_total_j
FROM dw.F_Livraison WHERE batch_id NOT LIKE 'S2-%' GROUP BY order_id"""
SQL_ETATS = "SELECT etat, latitude, longitude FROM stg.ref_etats"
SQL_DECISIONS = """
SELECT q.quarantaine_id, q.order_id, q.decision FROM etl.quarantaine q
WHERE q.decision IS NOT NULL
  AND q.quarantaine_id = (SELECT MAX(x.quarantaine_id) FROM etl.quarantaine x WHERE x.order_id = q.order_id AND x.decision IS NOT NULL)"""


# ----------------------------------------------------------------------------------------------------------------
# Données
# ----------------------------------------------------------------------------------------------------------------
def lire_sql():
    from commun import connexion
    with connexion() as cn:
        lire = lambda q: pd.read_sql(q, cn)
        art, pai, liv, etats, dec = lire(SQL_ARTICLES), lire(SQL_PAIEMENTS), lire(SQL_LIVRAISON), lire(SQL_ETATS), lire(SQL_DECISIONS)
        dec_l = dec_p = pd.DataFrame()
        if len(dec):
            ids = ",".join(str(int(i)) for i in dec.quarantaine_id)
            dec_l = lire(f"SELECT * FROM etl.quarantaine_lignes WHERE quarantaine_id IN ({ids})")
            dec_p = lire(f"SELECT * FROM etl.quarantaine_paiements WHERE quarantaine_id IN ({ids})")
    return art, pai, liv, etats, dec, dec_l, dec_p


def lire_csv():
    d = RACINE / "data" / "export"
    l = pd.read_csv(d / "lignes.csv", dtype=str)
    l = l[~l.order_status.isin(["canceled", "unavailable"])]
    p = pd.read_csv(d / "paiements.csv", dtype=str)
    art, pai, liv = g.depuis_staging(l, p)
    txt = (RACINE / "sql" / "02_referentiels.sql").read_text(encoding="utf-8")
    etats = pd.DataFrame(re.findall(r"\('([A-Z]{2})',N'[^']*',N'[^']*',N'[^']*',(-?[\d.]+),(-?[\d.]+)\)", txt),
                         columns=["etat", "latitude", "longitude"])
    vide = pd.DataFrame()
    return art, pai, liv, etats, pd.DataFrame(columns=["quarantaine_id", "order_id", "decision"]), vide, vide


def normaliser(art, pai, liv, etats):
    etats = etats.copy(); etats[["latitude", "longitude"]] = etats[["latitude", "longitude"]].astype(float)
    art = art.copy(); art[["prix", "frais_port"]] = art[["prix", "frais_port"]].astype(float)
    art["categorie"] = art.categorie.fillna("Non renseignée")
    pai = pai.astype({c: float for c in pai.columns if c != "order_id"})
    liv = liv.astype({c: float for c in liv.columns if c != "order_id"})
    return art, pai, liv, etats


# ----------------------------------------------------------------------------------------------------------------
# Entraînement et évaluation
# ----------------------------------------------------------------------------------------------------------------
def entrainer(X_train: pd.DataFrame, X_normales: pd.DataFrame) -> dict:
    """Un Isolation Forest par famille ; les commandes jugées NORMALE sont répliquées POIDS_NORMALE fois."""
    modeles, echelles = {}, {}
    for f, vs in FAMILLES.items():
        n = X_normales.dropna(subset=vs)
        donnees = pd.concat([X_train[vs]] + [n[vs]] * POIDS_NORMALE) if len(n) else X_train[vs]
        modeles[f] = IsolationForest(n_estimators=300, max_samples=512, random_state=GRAINE, n_jobs=-1).fit(donnees)
        echelles[f] = float(np.quantile(-modeles[f].score_samples(X_train[vs]), 0.99))
    sc = pd.DataFrame({f: -modeles[f].score_samples(X_train[vs]) / echelles[f] for f, vs in FAMILLES.items()}).max(axis=1)
    tout = pd.concat([X_train[VARIABLES], X_normales[VARIABLES]]) if len(X_normales) else X_train[VARIABLES]
    return {"modeles": modeles, "echelles": echelles, "seuil": float(np.quantile(sc, 1 - PART_QUARANTAINE)),
            "enveloppe": tout.agg(["min", "max"]).to_dict()}


def memoire_decisions(X_train: pd.DataFrame, X_norm: pd.DataFrame, X_err: pd.DataFrame) -> dict | None:
    """Commandes jugées par les analystes, en unités robustes (MAD de l'historique), par famille de variables."""
    if not len(X_norm) and not len(X_err):
        return None
    echelle = {v: max(float((X_train[v] - X_train[v].median()).abs().median()) * 1.4826, float(X_train[v].std()) * 0.1, 1e-6)
               for v in VARIABLES}
    decisions = {}
    for decision, Xd in (("NORMALE", X_norm), ("ERREUR", X_err)):
        if len(Xd):
            decisions[decision] = {"ids": list(Xd.index),
                                   "Z": Xd[VARIABLES].astype(float).values / np.array([echelle[v] for v in VARIABLES])}
    return {"echelle": echelle, "decisions": decisions, "rayon": RAYON_MEMOIRE}


def injecter(type_erreur, art, pai, liv, ids):
    """Mêmes erreurs que le notebook, sur les commandes ids de l'échantillon test."""
    a = art[art.order_id.isin(ids)].copy(); p = pai[pai.order_id.isin(ids)].copy(); lv = liv[liv.order_id.isin(ids)].copy()
    premier = ~a.duplicated("order_id")
    if type_erreur.startswith("Prix ×100"):
        a.loc[premier, "prix"] *= 100
    elif type_erreur == "Prix ÷100":
        a.loc[premier, "prix"] /= 100
    elif type_erreur.startswith("Frais de port ×15"):
        a.loc[premier, "frais_port"] *= 15
    elif type_erreur == "Paiement incohérent":
        p["paye_total"] *= 3
    elif type_erreur == "Délai impossible":
        lv[["delai_total_j", "delai_transport_j"]] = 0
    if "paiement ajusté" in type_erreur:
        nouveau = a.groupby("order_id")[["prix", "frais_port"]].sum().sum(axis=1)
        ancien = art[art.order_id.isin(ids)].groupby("order_id")[["prix", "frais_port"]].sum().sum(axis=1)
        p["paye_total"] = p.paye_total * p.order_id.map(nouveau / ancien)
    return a, p, lv


def evaluer(paquet, art_t, pai, liv, etats, ids_sains, ids_loin, X_normales_src, X_erreurs_src) -> dict:
    """Taux de détection par type d'erreur injectée, fausses alertes, et comportement sur les décisions des analystes."""
    X = lambda a, p, l, seulement=True: g.variables_commandes(a, p, l, paquet["references"], etats, VARIABLES, seulement)
    J = lambda Xv: g.juger(Xv, paquet, expliquer=False) if len(Xv) else pd.DataFrame(columns=["quarantaine", "if_seul"])
    r = {"fausses_alertes": float(J(X(art_t, pai, liv)).quarantaine.mean()), "injection": []}
    for t in TYPES:
        ids = ids_loin if t == "Délai impossible" else ids_sains
        j = J(X(*injecter(t, art_t, pai, liv, ids)))
        r["injection"].append({"Erreur injectée": t, "Commandes": len(j), "Détectée par R1–R7": "0 %",
                               "R8 : Isolation Forest seul": f"{j.if_seul.mean():.0%}",
                               "R8 : IF + enveloppe": f"{j.quarantaine.mean():.0%}", "_taux": float(j.quarantaine.mean())})
    r["detection_moyenne"] = float(np.mean([x["_taux"] for x in r["injection"]]))
    for nom, src in [("normales_encore_signalees", X_normales_src), ("erreurs_confirmees_detectees", X_erreurs_src)]:
        if src is not None and len(src[0]):
            r[nom] = float(J(X(*src, seulement=False)).quarantaine.mean())
    return r


def prochaine_version() -> str:
    nums = [int(m.group(1)) for f in g.MODELES_DIR.glob("gardien_if-v*.joblib") if (m := re.search(r"-v(\d+)\.joblib$", f.name))]
    return f"if-v{max(nums, default=1) + 1}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Ré-entraînement du gardien R8 avec les décisions des analystes")
    ap.add_argument("--source", choices=["sql", "csv"], default="sql")
    ap.add_argument("--sans-promotion", action="store_true")
    ap.add_argument("--forcer", action="store_true")
    a = ap.parse_args()

    actif_chemin = g.chemin_modele_actif()
    actif = g.charger_paquet(actif_chemin)
    print(f"Modèle actif : {actif['version']} ({actif_chemin.name})")

    art, pai, liv, etats, dec, dec_l, dec_p = lire_sql() if a.source == "sql" else lire_csv()
    art, pai, liv, etats = normaliser(art, pai, liv, etats)

    # décisions des analystes → variables calculées depuis les lignes conservées en quarantaine
    def depuis_decisions(decision):
        ids = set(dec.quarantaine_id[dec.decision == decision].astype(int))
        if not ids or dec_l.empty:
            return None
        l = dec_l[dec_l.quarantaine_id.astype(int).isin(ids)]
        p = dec_p[dec_p.quarantaine_id.astype(int).isin(ids)] if len(dec_p) else pd.DataFrame(
            columns=["order_id", "payment_value", "payment_installments"])
        return g.depuis_staging(l, p)
    src_normales, src_erreurs = depuis_decisions("NORMALE"), depuis_decisions("ERREUR")
    ids_decides = set(dec.order_id)
    art = art[~art.order_id.isin(ids_decides)]          # une commande libérée (R8-LIB) n'est comptée qu'une fois
    print(f"Décisions des analystes : {int((dec.decision == 'NORMALE').sum())} NORMALE, {int((dec.decision == 'ERREUR').sum())} ERREUR")

    # séparation 80 / 20 au niveau commande (ordre trié : reproductible)
    cmd = pd.Series(sorted(art.order_id.unique())).sample(frac=1, random_state=GRAINE)
    test = set(cmd.iloc[: int(len(cmd) * 0.2)])
    art_train, art_test = art[~art.order_id.isin(test)], art[art.order_id.isin(test)]

    ref = g.references_categories(pd.concat([art_train] + ([src_normales[0]] if src_normales else [])))
    X_train = g.variables_commandes(art_train, pai, liv, ref, etats, VARIABLES, livrees_seulement=True)
    X_norm = g.variables_commandes(*src_normales, ref, etats, VARIABLES) if src_normales else pd.DataFrame(columns=VARIABLES)
    X_err = g.variables_commandes(*src_erreurs, ref, etats, VARIABLES) if src_erreurs else pd.DataFrame(columns=VARIABLES)
    print(f"Apprentissage : {len(X_train):,} commandes historiques + {len(X_norm)} commandes NORMALE (×{POIDS_NORMALE})".replace(",", " "))

    version = prochaine_version()
    nouveau = {"version": version, "date_entrainement": dt.datetime.now().isoformat(timespec="seconds"),
               "source": "sql (dw) + décisions" if a.source == "sql" else "csv (data/export)",
               "familles": FAMILLES, "variables": VARIABLES, "libelles": actif["libelles"], "references": ref,
               "etats": etats, "part_quarantaine": PART_QUARANTAINE, "medianes": X_train[VARIABLES].median().to_dict(),
               "nb_commandes_entrainement": len(X_train), "parent": actif["version"],
               "decisions": {"NORMALE": len(X_norm), "ERREUR": 0 if src_erreurs is None else int(src_erreurs[0].order_id.nunique())},
               **entrainer(X_train, X_norm), "memoire": memoire_decisions(X_train, X_norm, X_err)}

    # évaluation des deux modèles sur le même échantillon test et les mêmes erreurs
    X_test_n = g.variables_commandes(art_test, pai, liv, nouveau["references"], etats, VARIABLES, livrees_seulement=True)
    j = g.juger(X_test_n, nouveau, expliquer=False)
    sains = pd.Series(j.index[~j.quarantaine]).sample(n=min(500, int((~j.quarantaine).sum())), random_state=GRAINE)
    loin = X_test_n.loc[j.index[~j.quarantaine]].query("distance_km > 1000").index.to_series()
    loin = loin.sample(n=min(500, len(loin)), random_state=GRAINE)
    resultats = {}
    for nom, paquet in [("actif", actif), ("nouveau", nouveau)]:
        resultats[nom] = evaluer(paquet, art_test, pai, liv, etats, set(sains), set(loin), src_normales, src_erreurs)

    comp = pd.DataFrame({"Erreur injectée": TYPES,
                         actif["version"]: [x["R8 : IF + enveloppe"] for x in resultats["actif"]["injection"]],
                         version: [x["R8 : IF + enveloppe"] for x in resultats["nouveau"]["injection"]]})
    lignes = [("Fausses alertes", "fausses_alertes"), ("Détection moyenne", "detection_moyenne"),
              ("Décisions NORMALE encore signalées", "normales_encore_signalees"),
              ("Erreurs confirmées détectées", "erreurs_confirmees_detectees")]
    for lib, cle in lignes:
        if cle in resultats["nouveau"] or cle in resultats["actif"]:
            comp.loc[len(comp)] = [lib] + [f"{resultats[k].get(cle, float('nan')):.1%}" for k in ("actif", "nouveau")]
    print("\nComparaison sur le même échantillon test (" + f"{len(X_test_n):,}".replace(",", " ") + " commandes) :")
    print(comp.to_string(index=False))
    print("(le modèle actif a pu voir une partie de ces commandes à son entraînement : sa colonne est un peu optimiste)")

    ra, rn = resultats["actif"], resultats["nouveau"]
    criteres = rn["fausses_alertes"] <= max(0.015, ra["fausses_alertes"] + 0.002) and \
        rn["detection_moyenne"] >= ra["detection_moyenne"] - 0.02
    promu = (criteres or a.forcer) and not a.sans_promotion

    nouveau["evaluation"] = {"fausses_alertes": rn["fausses_alertes"],
                             "injection": [{k: v for k, v in x.items() if not k.startswith("_")} for x in rn["injection"]],
                             **{k: v for k, v in rn.items() if k in ("detection_moyenne", "normales_encore_signalees",
                                                                    "erreurs_confirmees_detectees")}}
    chemin = g.MODELES_DIR / f"gardien_{version}.joblib"
    joblib.dump(nouveau, chemin)
    sortie = RACINE / "ml" / "sorties" / f"comparaison_{actif['version']}_{version}.csv"
    comp.to_csv(sortie, index=False, sep=";", encoding="utf-8-sig")
    if promu:
        (g.MODELES_DIR / "actif.txt").write_text(chemin.name, encoding="utf-8")
    print(f"\n{chemin.relative_to(RACINE)} enregistré ; comparaison : {sortie.relative_to(RACINE)}")
    print(("PROMU : le gardien utilisera " + version + " dès le prochain lot.") if promu else
          f"Non promu ({'--sans-promotion' if a.sans_promotion else 'critères non remplis'}) : {actif['version']} reste actif.")

    # suivi MLflow : la version de départ (si jamais journalisée), puis la nouvelle
    if not suivi_mlflow.version_deja_journalisee(actif["version"]):
        suivi_mlflow.journaliser_paquet(actif, actif_chemin, promu=not promu)
    extra = {k: rn[k] for k in ("detection_moyenne", "normales_encore_signalees", "erreurs_confirmees_detectees") if k in rn}
    suivi_mlflow.journaliser_paquet(nouveau, chemin, promu=promu, extra_metriques=extra,
                                    extra_params={"poids_normale": POIDS_NORMALE})
    return 0


if __name__ == "__main__":
    sys.exit(main())

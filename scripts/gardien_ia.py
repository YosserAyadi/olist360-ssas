"""R8 — Gardien qualité IA : met en quarantaine les commandes atypiques d'un lot, avant le chargement de l'entrepôt.

Modèle : ml/modeles/gardien_if-v1.joblib, entraîné par ml/01_gardien_ia_extraction_entrainement.ipynb
(un Isolation Forest par famille de variables + enveloppe apprise + seuil au 99e centile).

Usage :
  python scripts/gardien_ia.py scorer <batch_id>          appelé par le listener entre Incremental_validation.dtsx (R1-R7)
                                                          et Incremental.dtsx (chargement)
  python scripts/gardien_ia.py liste [--toutes]           commandes en quarantaine (en attente de décision par défaut)
  python scripts/gardien_ia.py decider <order_id> NORMALE|ERREUR
  python scripts/gardien_ia.py liberer                    recharge dans l'entrepôt les commandes jugées NORMALE

Les commandes sont scorées au grain commande. Une commande non livrée n'a pas de variables logistiques :
elle n'est jugée que sur la famille « montants ». Une commande sans paiement dans le lot n'est pas jugée.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import sys
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")   # pyodbc direct : fonctionne
MODELE = Path(os.environ.get("OLIST_R8_MODELE", RACINE / "ml" / "modeles" / "gardien_if-v1.joblib"))

# sortie console sûre quand DTExec ou le listener lancent le script (encodage de la console Windows)
for flux in (sys.stdout, sys.stderr):
    try:
        flux.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass


# ----------------------------------------------------------------------------------------------------------------
# Variables (mêmes définitions que le notebook d'entraînement)
# ----------------------------------------------------------------------------------------------------------------
def _haversine(lat1, lon1, lat2, lon2):
    r = np.radians
    a = np.sin(r(lat2 - lat1) / 2) ** 2 + np.cos(r(lat1)) * np.cos(r(lat2)) * np.sin(r(lon2 - lon1) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(a))


def construire_variables(lignes: pd.DataFrame, paiements: pd.DataFrame, paquet: dict) -> pd.DataFrame:
    """lignes : colonnes de stg.lignes ; paiements : colonnes de stg.paiements. Une ligne par commande payée.
    Les variables logistiques restent vides (NaN) pour une commande non livrée."""
    ref, e = paquet["references"], paquet["etats"].set_index("etat")
    a = lignes.copy()
    for c in ["price", "freight"]:
        a[c] = pd.to_numeric(a[c], errors="coerce").astype(float)
    for c in ["purchase_ts", "approved_ts", "carrier_ts", "delivered_ts", "estimated_ts"]:
        a[c] = pd.to_datetime(a[c], errors="coerce")
    a["product_category"] = a["product_category"].fillna("Non renseignée")

    cats = a["product_category"].map(ref["categories"])
    for col, cle in [("price", "lp"), ("freight", "lf")]:
        med = cats.map(lambda d: d[cle][0] if isinstance(d, dict) else ref["global"][cle][0]).astype(float)
        mad = cats.map(lambda d: d[cle][1] if isinstance(d, dict) else ref["global"][cle][1]).astype(float)
        a["z_" + col] = ((np.log1p(a[col]) - med) / mad).abs()
    a["distance_km"] = _haversine(a.seller_state.map(e.latitude).astype(float), a.seller_state.map(e.longitude).astype(float),
                                  a.customer_state.map(e.latitude).astype(float), a.customer_state.map(e.longitude).astype(float))

    c = a.groupby("order_id").agg(nb_articles=("price", "size"), prix=("price", "sum"), frais=("freight", "sum"),
                                  z_prix_max=("z_price", "max"), z_frais_max=("z_freight", "max"),
                                  distance_km=("distance_km", "max"), categorie=("product_category", "first"))
    p = paiements.copy()
    p["payment_value"] = pd.to_numeric(p.payment_value, errors="coerce").astype(float)
    p["payment_installments"] = pd.to_numeric(p.payment_installments, errors="coerce").astype(float)
    pa = p.groupby("order_id").agg(paye_total=("payment_value", "sum"), nb_paiements=("payment_value", "size"),
                                   nb_echeances_max=("payment_installments", "max"))
    c = c.join(pa, how="inner")

    # délais : mêmes DATEDIFF que etl.p_charger_faits (commandes livrées, grain commande × vendeur puis max)
    lv = a[(a.order_status == "delivered") & a.delivered_ts.notna() & a.estimated_ts.notna()]
    if len(lv):
        lv = lv.groupby(["order_id", "seller_id"]).agg(achat=("purchase_ts", "min"), appro=("approved_ts", "min"),
                                                      transp=("carrier_ts", "min"), livr=("delivered_ts", "max")).reset_index()
        jours = lambda d1, d2: (d2.dt.normalize() - d1.dt.normalize()).dt.days
        lv["delai_total_j"] = jours(lv.achat, lv.livr)
        lv["delai_approbation_h"] = (lv.appro.dt.floor("h") - lv.achat.dt.floor("h")).dt.total_seconds() // 3600
        lv["delai_transport_j"] = jours(lv.transp, lv.livr)
        lv = lv.groupby("order_id")[["delai_approbation_h", "delai_transport_j", "delai_total_j"]].max()
        c = c.join(lv, how="left")
    else:
        c[["delai_approbation_h", "delai_transport_j", "delai_total_j"]] = np.nan

    c["log_montant"] = np.log1p(c.prix + c.frais)
    c["log_ratio_frais_prix"] = np.log((c.frais + 1) / (c.prix + 1))
    c["log_ratio_paye_attendu"] = np.log((c.paye_total + 1) / (c.prix + c.frais + 1))
    c["log_vitesse"] = np.where(c.delai_total_j.notna(),
                                np.log1p(c.distance_km / (c.delai_total_j.clip(lower=0) + 1)), np.nan)
    c = c.replace([np.inf, -np.inf], np.nan)
    c[paquet["variables"]] = c[paquet["variables"]].astype(float)
    return c


# ----------------------------------------------------------------------------------------------------------------
# Score, enveloppe et explication
# ----------------------------------------------------------------------------------------------------------------
def _lisible(v: str, x: float) -> str:
    if v == "log_montant":
        return f"{math.expm1(x):,.2f} R$".replace(",", " ")
    if v in ("log_ratio_frais_prix", "log_ratio_paye_attendu"):
        return f"{math.exp(x):.2f}"
    if v == "log_vitesse":
        return f"{math.expm1(x):,.0f}".replace(",", " ")
    if v.startswith("z_"):
        return f"{x:.1f} écarts-types"
    return f"{x:,.0f}".replace(",", " ")


def juger(X: pd.DataFrame, paquet: dict) -> pd.DataFrame:
    """Renvoie, pour chaque commande jugée : score, famille, quarantaine (bool) et motif (pour les commandes en quarantaine)."""
    familles, modeles, echelles = paquet["familles"], paquet["modeles"], paquet["echelles"]
    env = pd.DataFrame(paquet["enveloppe"])                      # index min / max, colonnes = variables
    scores = pd.DataFrame(index=X.index, dtype=float)
    for f, vs in familles.items():
        ok = X[vs].notna().all(axis=1)
        scores[f] = np.nan
        if ok.any():
            scores.loc[ok, f] = -modeles[f].score_samples(X.loc[ok, vs]) / echelles[f]
    jugees = scores.notna().any(axis=1)
    X, scores = X[jugees], scores[jugees]
    res = pd.DataFrame(index=X.index)
    res["score"] = scores.max(axis=1)
    res["famille"] = scores.idxmax(axis=1)

    variables = paquet["variables"]
    dehors = (X[variables] < env.loc["min", variables]) | (X[variables] > env.loc["max", variables])
    res["hors_enveloppe"] = dehors.idxmax(axis=1).where(dehors.any(axis=1))
    res["quarantaine"] = (res.score > paquet["seuil"]) | res.hors_enveloppe.notna()
    res["motif"] = None

    q = res[res.quarantaine]
    if q.empty:
        return res
    lib, med = paquet["libelles"], paquet["medianes"]
    motifs = {}
    for oid in q[q.hors_enveloppe.notna()].index:            # valeur jamais vue dans l'historique
        v = q.at[oid, "hors_enveloppe"]
        motifs[oid] = (f"[enveloppe] {lib[v]} = {_lisible(v, X.at[oid, v])}, jamais observé dans l'historique "
                       f"(de {_lisible(v, env.at['min', v])} à {_lisible(v, env.at['max', v])})")
    reste = q[q.hors_enveloppe.isna()]
    if not reste.empty:
        import shap                                          # chargé seulement s'il y a quelque chose à expliquer
        for f, vs in familles.items():
            sous = reste[reste.famille == f]
            if sous.empty:
                continue
            sv = shap.TreeExplainer(modeles[f]).shap_values(X.loc[sous.index, vs])
            for i, oid in enumerate(sous.index):
                idx = np.argsort(sv[i])[:2]                   # contributions les plus négatives = vers l'anomalie
                motifs[oid] = f"[{f}] " + " ; ".join(
                    f"{lib[vs[j]]} = {_lisible(vs[j], X.at[oid, vs[j]])} (normale {_lisible(vs[j], med[vs[j]])})" for j in idx)
    res.loc[list(motifs), "motif"] = pd.Series(motifs)
    res.loc[res.quarantaine & res.hors_enveloppe.notna(), "famille"] = "enveloppe"
    return res


def charger_paquet() -> dict:
    return joblib.load(MODELE)


# ----------------------------------------------------------------------------------------------------------------
# Commandes
# ----------------------------------------------------------------------------------------------------------------
def cmd_scorer(batch_id: str) -> int:
    from commun import connexion
    if not MODELE.exists():
        print(f"R8 : modèle absent ({MODELE}) - lot {batch_id} chargé sans contrôle R8. "
              "Exécuter ml/01_gardien_ia_extraction_entrainement.ipynb.")
        return 0
    paquet = charger_paquet()
    with connexion(autocommit=False) as cn:
        cur = cn.cursor()
        cur.execute("EXEC etl.p_preparer_quarantaine ?", batch_id)
        lignes = pd.read_sql("SELECT order_id, order_item_id, order_status, product_category, seller_id, seller_state, "
                             "customer_state, purchase_ts, approved_ts, carrier_ts, delivered_ts, estimated_ts, price, freight "
                             "FROM stg.lignes WHERE batch_id = ?", cn, params=[batch_id])
        paiements = pd.read_sql("SELECT order_id, payment_value, payment_installments FROM stg.paiements WHERE batch_id = ?",
                                cn, params=[batch_id])
        res = pd.DataFrame()
        if len(lignes):
            res = juger(construire_variables(lignes, paiements, paquet), paquet)
        q = res[res.quarantaine] if len(res) else res
        if len(q):
            cur.executemany(
                "INSERT etl.quarantaine (batch_id, order_id, score_anomalie, famille, motif, version_modele) VALUES (?, ?, ?, ?, ?, ?)",
                [(batch_id, oid, round(float(r.score), 4), r.famille, str(r.motif)[:400], paquet["version"])
                 for oid, r in q.iterrows()])
            cur.execute("EXEC etl.p_mettre_en_quarantaine ?", batch_id)
        cn.commit()
    n_cmd = lignes.order_id.nunique() if len(lignes) else 0
    print(f"R8 {batch_id} : {n_cmd} commandes, {len(res)} jugées, {len(q)} en quarantaine (modèle {paquet['version']})")
    for oid, r in q.iterrows():
        print(f"  {oid}  score {r.score:.3f}  {r.motif}")
    return 0


def cmd_liste(toutes: bool) -> int:
    from commun import connexion
    filtre = "" if toutes else "WHERE decision IS NULL"
    with connexion() as cn:
        df = pd.read_sql(f"SELECT quarantaine_id, horodatage, batch_id, order_id, score_anomalie, famille, motif, decision, "
                         f"libere_le FROM etl.quarantaine {filtre} ORDER BY quarantaine_id DESC", cn)
    if df.empty:
        print("Aucune commande en quarantaine" + ("." if toutes else " en attente de décision."))
        return 0
    with pd.option_context("display.max_colwidth", 120, "display.width", 250, "display.max_rows", 200):
        print(df.to_string(index=False))
    return 0


def cmd_decider(order_id: str, decision: str) -> int:
    from commun import connexion
    with connexion() as cn:
        cn.execute("EXEC etl.p_decider_quarantaine ?, ?", order_id, decision.upper())
    print(f"{order_id} : décision {decision.upper()} enregistrée.")
    if decision.upper() == "NORMALE":
        print("Pour la recharger dans l'entrepôt : python scripts/gardien_ia.py liberer")
    return 0


def cmd_liberer() -> int:
    from commun import connexion, nouveau_batch
    batch_id = nouveau_batch("R8-LIB")
    with connexion() as cn:
        n = cn.execute("SELECT COUNT(*) FROM etl.quarantaine WHERE decision = 'NORMALE' AND libere_le IS NULL").fetchone()[0]
        if n == 0:
            print("Aucune commande jugée NORMALE à libérer.")
            return 0
        cn.execute("EXEC etl.p_debut_lot ?, 'R8_LIBERATION', NULL", batch_id)
        try:
            for proc in ("p_liberer_quarantaine", "p_charger_dimensions", "p_charger_faits"):
                cn.execute(f"EXEC etl.{proc} ?", batch_id)
            lignes = cn.execute("SELECT COUNT(*) FROM stg.lignes WHERE batch_id = ?", batch_id).fetchone()[0]
            cn.execute("UPDATE etl.journal_lots SET fin = SYSDATETIME(), statut = 'OK', lignes_lues = ?, lignes_chargees = ?, "
                       "lignes_rejetees = 0, doublons_ecartes = 0, controle_ok = 1, message = ? WHERE batch_id = ?",
                       lignes, lignes, f"Libération R8 : {n} commandes jugées NORMALE rechargées", batch_id)
        except Exception as e:
            cn.execute("EXEC etl.p_echec_lot ?, ?", batch_id, str(e)[:3900])
            raise
    print(f"{batch_id} : {n} commandes libérées ({lignes} lignes) et chargées dans l'entrepôt.")
    print("Le cube les verra au prochain traitement (prochain lot du listener, ou ssas\\construire_cube.ps1 -Traiter).")
    return 0


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    ap = argparse.ArgumentParser(description="R8 - gardien qualité IA (quarantaine)")
    sp = ap.add_subparsers(dest="commande", required=True)
    s = sp.add_parser("scorer"); s.add_argument("batch_id")
    s = sp.add_parser("liste"); s.add_argument("--toutes", action="store_true")
    s = sp.add_parser("decider"); s.add_argument("order_id"); s.add_argument("decision", choices=["NORMALE", "ERREUR", "normale", "erreur"])
    sp.add_parser("liberer")
    a = ap.parse_args()
    if a.commande == "scorer":
        return cmd_scorer(a.batch_id)
    if a.commande == "liste":
        return cmd_liste(a.toutes)
    if a.commande == "decider":
        return cmd_decider(a.order_id, a.decision)
    return cmd_liberer()


if __name__ == "__main__":
    sys.exit(main())

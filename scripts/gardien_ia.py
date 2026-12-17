"""R8 — Gardien qualité IA : met en quarantaine les commandes atypiques d'un lot, avant le chargement de l'entrepôt.

Modèle : le modèle actif nommé dans ml/modeles/actif.txt (à défaut gardien_if-v1.joblib), entraîné par
ml/01_gardien_ia_extraction_entrainement.ipynb (v1) puis ml/reentrainer.py (v2, v3… à partir des décisions des analystes) :
un Isolation Forest par famille de variables + enveloppe apprise + seuil au 99e centile.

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
MODELES_DIR = RACINE / "ml" / "modeles"


def chemin_modele_actif() -> Path:
    """OLIST_R8_MODELE > ml/modeles/actif.txt (écrit par ml/reentrainer.py lors d'une promotion) > gardien_if-v1.joblib."""
    if os.environ.get("OLIST_R8_MODELE"):
        return Path(os.environ["OLIST_R8_MODELE"])
    actif = MODELES_DIR / "actif.txt"
    if actif.exists() and actif.read_text(encoding="utf-8").strip():
        return MODELES_DIR / actif.read_text(encoding="utf-8").strip()
    return MODELES_DIR / "gardien_if-v1.joblib"


MODELE = chemin_modele_actif()

# Définitions de référence des variables (utilisées par le notebook, ml/reentrainer.py et le gardien en production)
FAMILLES = {   # un modèle par famille d'erreurs : les longs retards (réels) ne masquent pas les erreurs de montant
    "montants":   ["nb_articles", "log_montant", "z_prix_max", "z_frais_max", "log_ratio_frais_prix",
                   "log_ratio_paye_attendu", "nb_paiements", "nb_echeances_max"],
    "logistique": ["delai_approbation_h", "delai_transport_j", "delai_total_j", "distance_km", "log_vitesse"],
}
VARIABLES = [v for vs in FAMILLES.values() for v in vs]
LIBELLES = {
    "nb_articles": "nombre d'articles", "log_montant": "montant de la commande (R$)",
    "z_prix_max": "écart du prix à la normale de sa catégorie", "z_frais_max": "écart des frais de port à la normale de la catégorie",
    "log_ratio_frais_prix": "frais de port / prix", "log_ratio_paye_attendu": "montant payé / montant attendu",
    "nb_paiements": "nombre de paiements", "nb_echeances_max": "nombre d'échéances",
    "delai_approbation_h": "délai d'approbation (h)", "delai_transport_j": "délai de transport (j)",
    "delai_total_j": "délai total de livraison (j)",
    "distance_km": "distance vendeur → client (km)", "log_vitesse": "vitesse de livraison (km/j)"}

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


def references_categories(art: pd.DataFrame, min_articles: int = 30) -> dict:
    """Médiane et MAD (en log) du prix et des frais de port par catégorie ; repli global si la catégorie est trop petite.
    art : colonnes categorie, prix, frais_port (un article par ligne)."""
    a = art.assign(lp=np.log1p(art.prix.astype(float)), lf=np.log1p(art.frais_port.astype(float)))
    mad = lambda x: max(float((x - x.median()).abs().median()) * 1.4826, 0.05)
    ref = {"global": {"lp": (a.lp.median(), mad(a.lp)), "lf": (a.lf.median(), mad(a.lf))}, "categories": {}}
    for cat, g in a.groupby("categorie"):
        if len(g) >= min_articles:
            ref["categories"][cat] = {"lp": (g.lp.median(), mad(g.lp)), "lf": (g.lf.median(), mad(g.lf))}
    return ref


def variables_commandes(art: pd.DataFrame, pai: pd.DataFrame, liv: pd.DataFrame, ref: dict, etats: pd.DataFrame,
                        variables: list[str], livrees_seulement: bool = False) -> pd.DataFrame:
    """Une ligne par commande payée avec les 13 variables.
    art : order_id, categorie, prix, frais_port, etat_vendeur, etat_client (un article par ligne)
    pai : order_id, paye_total, nb_paiements, nb_echeances_max (une ligne par commande)
    liv : order_id, delai_approbation_h, delai_transport_j, delai_total_j (commandes livrées)
    livrees_seulement=True : comme à l'entraînement (commandes livrées et payées) ; sinon une commande non livrée
    garde des variables logistiques vides (elle sera jugée sur la famille « montants » seule)."""
    e = etats.set_index("etat")
    a = art.copy()
    a["prix"], a["frais_port"] = a.prix.astype(float), a.frais_port.astype(float)
    a["categorie"] = a.categorie.fillna("Non renseignée")
    cats = a.categorie.map(ref["categories"])
    for col, cle in [("prix", "lp"), ("frais_port", "lf")]:
        med = cats.map(lambda d: d[cle][0] if isinstance(d, dict) else ref["global"][cle][0]).astype(float)
        mad = cats.map(lambda d: d[cle][1] if isinstance(d, dict) else ref["global"][cle][1]).astype(float)
        a["z_" + col] = ((np.log1p(a[col]) - med) / mad).abs()
    a["distance_km"] = _haversine(a.etat_vendeur.map(e.latitude).astype(float), a.etat_vendeur.map(e.longitude).astype(float),
                                  a.etat_client.map(e.latitude).astype(float), a.etat_client.map(e.longitude).astype(float))
    c = a.groupby("order_id").agg(nb_articles=("prix", "size"), prix=("prix", "sum"), frais=("frais_port", "sum"),
                                  z_prix_max=("z_prix", "max"), z_frais_max=("z_frais_port", "max"),
                                  distance_km=("distance_km", "max"), categorie=("categorie", "first"))
    c = c.join(pai.set_index("order_id")[["paye_total", "nb_paiements", "nb_echeances_max"]].astype(float), how="inner")
    l = liv.set_index("order_id")[["delai_approbation_h", "delai_transport_j", "delai_total_j"]].astype(float)
    c = c.join(l, how="inner" if livrees_seulement else "left")
    c["log_montant"] = np.log1p(c.prix + c.frais)
    c["log_ratio_frais_prix"] = np.log((c.frais + 1) / (c.prix + 1))
    c["log_ratio_paye_attendu"] = np.log((c.paye_total + 1) / (c.prix + c.frais + 1))
    c["log_vitesse"] = np.where(c.delai_total_j.notna(), np.log1p(c.distance_km / (c.delai_total_j.clip(lower=0) + 1)), np.nan)
    c = c.replace([np.inf, -np.inf], np.nan)
    c[variables] = c[variables].astype(float)
    return c.dropna(subset=variables) if livrees_seulement else c


def depuis_staging(lignes: pd.DataFrame, paiements: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Colonnes de stg.lignes / stg.paiements (ou de etl.quarantaine_*) → (articles, paiements par commande, délais).
    Délais : mêmes DATEDIFF que etl.p_charger_faits (commandes livrées, grain commande × vendeur puis max)."""
    a = lignes.copy()
    for c in ["price", "freight"]:
        a[c] = pd.to_numeric(a[c], errors="coerce").astype(float)
    for c in ["purchase_ts", "approved_ts", "carrier_ts", "delivered_ts", "estimated_ts"]:
        a[c] = pd.to_datetime(a[c], errors="coerce")
    art = a.rename(columns={"product_category": "categorie", "price": "prix", "freight": "frais_port",
                            "seller_state": "etat_vendeur", "customer_state": "etat_client"})[
        ["order_id", "categorie", "prix", "frais_port", "etat_vendeur", "etat_client"]]
    p = paiements.copy()
    p["payment_value"] = pd.to_numeric(p.payment_value, errors="coerce").astype(float)
    p["payment_installments"] = pd.to_numeric(p.payment_installments, errors="coerce").astype(float)
    pai = p.groupby("order_id").agg(paye_total=("payment_value", "sum"), nb_paiements=("payment_value", "size"),
                                    nb_echeances_max=("payment_installments", "max")).reset_index()
    lv = a[(a.order_status == "delivered") & a.delivered_ts.notna() & a.estimated_ts.notna()]
    colonnes = ["order_id", "delai_approbation_h", "delai_transport_j", "delai_total_j"]
    if lv.empty:
        return art, pai, pd.DataFrame(columns=colonnes)
    lv = lv.groupby(["order_id", "seller_id"]).agg(achat=("purchase_ts", "min"), appro=("approved_ts", "min"),
                                                  transp=("carrier_ts", "min"), livr=("delivered_ts", "max")).reset_index()
    jours = lambda d1, d2: (d2.dt.normalize() - d1.dt.normalize()).dt.days
    lv["delai_total_j"] = jours(lv.achat, lv.livr)
    lv["delai_approbation_h"] = (lv.appro.dt.floor("h") - lv.achat.dt.floor("h")).dt.total_seconds() // 3600
    lv["delai_transport_j"] = jours(lv.transp, lv.livr)
    liv = lv.groupby("order_id")[colonnes[1:]].max().reset_index()
    return art, pai, liv


def construire_variables(lignes: pd.DataFrame, paiements: pd.DataFrame, paquet: dict) -> pd.DataFrame:
    """Variables d'un lot (colonnes du staging), avec les références du modèle."""
    art, pai, liv = depuis_staging(lignes, paiements)
    return variables_commandes(art, pai, liv, paquet["references"], paquet["etats"], paquet["variables"])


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


def juger(X: pd.DataFrame, paquet: dict, expliquer: bool = True) -> pd.DataFrame:
    """Renvoie, pour chaque commande jugée : score, famille, hors_enveloppe, if_seul (score > seuil), quarantaine (bool)
    et motif (pour les commandes en quarantaine ; expliquer=False saute l'explication SHAP, pour les évaluations)."""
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
    res["if_seul"] = res.score > paquet["seuil"]
    res["quarantaine"] = res.if_seul | res.hors_enveloppe.notna()
    res["motif"] = None
    # mémoire des décisions (modèles ré-entraînés) : un cas très proche d'une commande déjà jugée par un analyste
    # suit la même décision — NORMALE : plus de quarantaine ; ERREUR : quarantaine même sous le seuil
    res["comme"], res["decision_memoire"] = None, None
    memoire = paquet.get("memoire")
    if memoire:
        variables = paquet["variables"]
        Z = X[variables].values / np.array([memoire["echelle"][v] for v in variables])
        for decision in ("NORMALE", "ERREUR"):           # ERREUR en dernier : en cas de doute, la prudence l'emporte
            m = memoire["decisions"].get(decision)
            if not m or not len(m["ids"]):
                continue
            ecarts = []                                  # écart moyen (en MAD) par famille, NaN si une variable manque
            for vs in familles.values():
                k = [variables.index(v) for v in vs]
                ecarts.append(np.sqrt(((Z[:, None, k] - m["Z"][None, :, k]) ** 2).mean(axis=2)))
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                d = np.nanmax(np.stack(ecarts), axis=0)  # la commande entière doit ressembler, famille par famille
            d = np.where(np.isnan(d), np.inf, d)
            proche = d.min(axis=1) <= memoire["rayon"]
            idx = X.index[proche]
            res.loc[idx, "comme"] = [m["ids"][k] for k in d.argmin(axis=1)[proche]]
            res.loc[idx, "decision_memoire"] = decision
        res.loc[res.decision_memoire == "NORMALE", "quarantaine"] = False
        res.loc[res.decision_memoire == "ERREUR", "quarantaine"] = True

    q = res[res.quarantaine]
    if q.empty or not expliquer:
        res.loc[res.quarantaine & res.hors_enveloppe.notna(), "famille"] = "enveloppe"
        res.loc[res.decision_memoire == "ERREUR", "famille"] = "memoire"
        return res
    lib, med = paquet["libelles"], paquet["medianes"]
    motifs = {}
    for oid in q[q.decision_memoire == "ERREUR"].index:      # même profil qu'une erreur déjà confirmée
        motifs[oid] = f"[mémoire] très proche de la commande {q.at[oid, 'comme']}, jugée ERREUR par un analyste"
    q = q[q.decision_memoire != "ERREUR"]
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
    res.loc[res.decision_memoire == "ERREUR", "famille"] = "memoire"
    return res


def charger_paquet(chemin: Path | None = None) -> dict:
    return joblib.load(chemin or MODELE)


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
        if cur.execute("SELECT OBJECT_ID('etl.r8_lots')").fetchone()[0] is not None:   # suivi par lot (sql/05)
            cur.execute("DELETE etl.r8_lots WHERE batch_id = ?", batch_id)
            cur.execute("INSERT etl.r8_lots (batch_id, commandes, commandes_jugees, en_quarantaine, version_modele, seuil) "
                        "VALUES (?, ?, ?, ?, ?, ?)", batch_id, int(lignes.order_id.nunique()) if len(lignes) else 0,
                        int(len(res)), int(len(q)), paquet["version"], float(paquet["seuil"]))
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
    import qualite_es
    qualite_es.publier_sans_erreur(order_id=order_id)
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
    import qualite_es
    qualite_es.publier_sans_erreur()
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

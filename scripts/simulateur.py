"""S2 — Simulateur de nouvelles commandes (flux d'événements JSON).

Dépose un fichier JSON toutes les --cadence secondes dans landing/orders/ (dossier surveillé par le listener).
Chaque fichier = un lot de --min..--max commandes, construites à partir de vrais articles, vendeurs et clients
Olist tirés au hasard (prix et frais de port réalistes). Deux types d'événements :
  * commande créée   : achat maintenant, statut approved, date de livraison estimée dans 7 à 30 jours ;
  * commande livrée  : mise à jour d'une commande simulée précédente (même order_id, maj_ts plus récent,
                       statut delivered, achat 3 à 25 jours plus tôt) -> peut être en retard.
Anomalies injectées volontairement (--taux-anomalies, défaut 5 %) pour tester les règles de rejet :
  doublon exact (R1), prix négatif (R6), livraison avant l'achat (R7), État inconnu « XX » (R4), date illisible (R5).
Erreurs « R8 » injectées (--taux-r8, défaut 0 = aucune) pour évaluer le gardien qualité IA dans le flux : elles passent
toutes les règles R1-R7 (prix ×100 ou ÷100, frais de port ×15, paiement ×3, livraison le jour même à plus de 1 000 km).
Chaque erreur R8 est journalisée dans data/verite_r8.csv (vérité terrain lue par ml/evaluer_flux.py).

Usage : python scripts/simulateur.py [--cadence 20] [--min 5] [--max 20] [--fichiers 0 (=infini)] [--graine 42]
                                     [--taux-anomalies 0.05] [--taux-r8 0.05]
"""
from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import json
import random
import time
import uuid


from commun import DATA, LANDING

RAW = DATA / "raw"
VERITE_R8 = DATA / "verite_r8.csv"
TYPES_R8 = ["prix_x100", "prix_x100_paiement_ajuste", "prix_div100", "frais_x15", "paiement_x3", "delai_impossible"]
SUD_SUDESTE = {"SP", "RJ", "MG", "ES", "PR", "SC", "RS"}
NORD_NORDESTE = {"AM", "RR", "AC", "RO", "AP", "PA", "TO", "MA", "PI", "CE", "RN", "PB", "PE", "AL", "SE", "BA"}
TYPES_PAIEMENT = ["credit_card", "boleto", "voucher", "debit_card"]
POIDS_PAIEMENT = [74, 19, 5, 2]          # proportions observées dans order_payments (profilage)


MODELES = DATA / "ref" / "modeles_simulateur.json"


def charger_modeles():
    """Échantillon de vrais articles (produit, vendeur, prix) et clients Olist, préparé une fois puis relu
    (petit fichier : le simulateur tourne en continu et doit rester léger en mémoire)."""
    if not MODELES.exists():
        import pandas as pd          # seulement pour préparer l'échantillon
        items = pd.read_csv(RAW / "olist_order_items_dataset.csv", usecols=["product_id", "seller_id", "price", "freight_value"])
        prod = pd.read_csv(RAW / "olist_products_dataset.csv", usecols=["product_id", "product_category_name"])
        trad = pd.read_csv(RAW / "product_category_name_translation.csv")
        vend = pd.read_csv(RAW / "olist_sellers_dataset.csv", dtype=str)
        cli = pd.read_csv(RAW / "olist_customers_dataset.csv", dtype=str)
        items = (items.sample(5000, random_state=1).merge(prod, on="product_id", how="left")
                      .merge(trad, on="product_category_name", how="left").merge(vend, on="seller_id", how="left"))
        items = items.astype(object).where(items.notna(), None)
        MODELES.write_text(json.dumps({"items": items.to_dict("records"),
                                       "clients": cli.sample(5000, random_state=2).to_dict("records")}), encoding="utf-8")
    m = json.loads(MODELES.read_text(encoding="utf-8"))
    return m["items"], m["clients"]


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S")


def nouvelle_commande(items, clients, maintenant):
    c = random.choice(clients)
    lignes = random.sample(items, k=random.choice([1, 1, 1, 1, 2, 3]))
    articles = []
    for i, it in enumerate(lignes, start=1):
        articles.append({
            "order_item_id": i, "product_id": it["product_id"],
            "product_category": it["product_category_name"], "category_en": it["product_category_name_english"],
            "seller_id": it["seller_id"], "seller_city": it["seller_city"], "seller_state": it["seller_state"],
            "price": round(float(it["price"]), 2), "freight": round(float(it["freight_value"]), 2),
        })
    total = round(sum(a["price"] + a["freight"] for a in articles), 2)
    type_p = random.choices(TYPES_PAIEMENT, POIDS_PAIEMENT)[0]
    return {
        "order_id": uuid.uuid4().hex, "order_status": "approved", "maj_ts": iso(maintenant),
        "customer": {"customer_unique_id": c["customer_unique_id"], "zip": c["customer_zip_code_prefix"],
                     "city": c["customer_city"], "state": c["customer_state"]},
        "purchase_ts": iso(maintenant), "approved_ts": iso(maintenant + dt.timedelta(minutes=random.randint(1, 90))),
        "carrier_ts": None, "delivered_ts": None,
        "estimated_ts": iso(maintenant + dt.timedelta(days=random.randint(7, 30))),
        "items": articles,
        "payments": [{"payment_sequential": 1, "payment_type": type_p,
                      "payment_installments": random.randint(1, 10) if type_p == "credit_card" else 1,
                      "payment_value": total}],
        "review": None,
    }


def livrer(cmd, maintenant):
    """Version « livrée » d'une commande : on la vieillit pour simuler une livraison de 3 à 25 jours."""
    d = json.loads(json.dumps(cmd))
    achat = maintenant - dt.timedelta(days=random.randint(3, 25), hours=random.randint(0, 23))
    d.update(order_status="delivered", maj_ts=iso(maintenant), purchase_ts=iso(achat),
             approved_ts=iso(achat + dt.timedelta(hours=random.randint(1, 30))),
             carrier_ts=iso(achat + dt.timedelta(days=random.randint(1, 3))),
             delivered_ts=iso(maintenant),
             estimated_ts=iso(achat + dt.timedelta(days=random.randint(5, 24))))
    en_retard = maintenant > dt.datetime.fromisoformat(d["estimated_ts"])
    d["review"] = {"review_score": random.choice([1, 2, 3] if en_retard else [3, 4, 5, 5, 5]),
                   "review_ts": iso(maintenant + dt.timedelta(hours=random.randint(1, 48)))}
    return d


def anomalie(cmd, lot):
    """Injecte une anomalie ; renvoie son code (R1, R4, R5, R6, R7)."""
    code = random.choice(["R1", "R4", "R5", "R6", "R7"])
    if code == "R1":
        lot.append(json.loads(json.dumps(cmd)))                   # doublon exact
    elif code == "R4":
        cmd["customer"]["state"] = "XX"
    elif code == "R5":
        cmd["purchase_ts"] = "31/02/2026 25:61"
    elif code == "R6":
        cmd["items"][0]["price"] = -abs(cmd["items"][0]["price"])
    elif code == "R7":
        achat = dt.datetime.fromisoformat(cmd["purchase_ts"])
        cmd["delivered_ts"] = iso(achat - dt.timedelta(days=2))
        cmd["order_status"] = "delivered"
    return code


def erreur_r8(cmd, clients):
    """Copie de la commande avec une erreur qui passe R1-R7 ; renvoie (copie, type) ou (None, None)."""
    d = copy.deepcopy(cmd)
    possibles = TYPES_R8 if d["order_status"] == "delivered" else TYPES_R8[:-1]
    t = random.choice(possibles)
    art = d["items"][0]
    if t.startswith("prix_x100"):
        art["price"] = round(art["price"] * 100, 2)
        if t == "prix_x100_paiement_ajuste":      # l'erreur est recopiée dans le paiement : seul le modèle peut la voir
            d["payments"][0]["payment_value"] = round(sum(a["price"] + a["freight"] for a in d["items"]), 2)
    elif t == "prix_div100":
        art["price"] = max(round(art["price"] / 100, 2), 0.01)
    elif t == "frais_x15":
        art["freight"] = round(max(art["freight"], 5.0) * 15, 2)
    elif t == "paiement_x3":
        d["payments"][0]["payment_value"] = round(d["payments"][0]["payment_value"] * 3, 2)
    else:                                          # livrée le jour même, client à l'autre bout du Brésil
        loin = NORD_NORDESTE if art.get("seller_state") in SUD_SUDESTE else SUD_SUDESTE - {"SP", "RJ", "MG", "ES"}
        candidats = [c for c in clients if c["customer_state"] in loin]
        if not candidats:
            return None, None
        c = random.choice(candidats)
        d["customer"] = {"customer_unique_id": c["customer_unique_id"], "zip": c["customer_zip_code_prefix"],
                         "city": c["customer_city"], "state": c["customer_state"]}
        livraison = dt.datetime.fromisoformat(d["delivered_ts"])
        achat = livraison - dt.timedelta(hours=3)
        d.update(purchase_ts=iso(achat), approved_ts=iso(achat + dt.timedelta(minutes=20)),
                 carrier_ts=iso(achat + dt.timedelta(hours=1)), estimated_ts=iso(achat + dt.timedelta(days=10)))
    return d, t


def journaliser_r8(lignes) -> None:
    nouveau = not VERITE_R8.exists()
    with VERITE_R8.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if nouveau:
            w.writerow(["horodatage", "fichier", "order_id", "type_erreur", "statut"])
        w.writerows(lignes)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cadence", type=float, default=20)
    ap.add_argument("--min", type=int, default=5)
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--fichiers", type=int, default=0)
    ap.add_argument("--taux-anomalies", type=float, default=0.05)
    ap.add_argument("--taux-r8", type=float, default=0.0, help="part des commandes recevant une erreur R8 (ex. 0.05)")
    ap.add_argument("--graine", type=int, default=None)
    a = ap.parse_args()
    if a.graine is not None:
        random.seed(a.graine)
    items, clients = charger_modeles()
    LANDING.mkdir(parents=True, exist_ok=True)
    en_cours, n = [], 0
    while a.fichiers == 0 or n < a.fichiers:
        maintenant = dt.datetime.now().replace(microsecond=0)
        lot, anomalies, verite = [], [], []
        nom = f"commandes_{maintenant:%Y%m%d_%H%M%S}_{n:05d}.json"
        livrables = len(en_cours)            # seules les commandes des fichiers précédents peuvent être livrées
        for _ in range(random.randint(a.min, a.max)):
            if livrables and random.random() < 0.4:
                cmd = livrer(en_cours.pop(random.randrange(livrables)), maintenant)
                livrables -= 1
            else:
                cmd = nouvelle_commande(items, clients, maintenant)
                en_cours.append(cmd)
            if random.random() < a.taux_anomalies:
                anomalies.append(anomalie(cmd, lot))
            elif random.random() < a.taux_r8:      # erreur R8 sur une copie : la commande « en cours » reste saine
                faux, t = erreur_r8(cmd, clients)
                if faux is not None:
                    cmd = faux
                    anomalies.append("R8:" + t)
                    verite.append([iso(maintenant), nom, cmd["order_id"], t, cmd["order_status"]])
            lot.append(cmd)
        tmp = LANDING / (nom + ".part")                         # écriture atomique : le listener ignore .part
        tmp.write_text(json.dumps({"genere_le": iso(maintenant), "commandes": lot}, ensure_ascii=False), encoding="utf-8")
        tmp.rename(LANDING / nom)
        if verite:
            journaliser_r8(verite)
        n += 1
        print(f"{nom} : {len(lot)} événements, anomalies injectées {anomalies or '-'}", flush=True)
        if a.fichiers == 0 or n < a.fichiers:
            time.sleep(a.cadence)


if __name__ == "__main__":
    main()

"""Listener (watchdog) : surveille landing/orders/ et déclenche l'ETL incrémental à chaque fichier JSON déposé.

Pour chaque fichier :
  1. lecture du JSON (illisible -> error/ + journal en ECHEC) ;
  2. extraction : aplatissement des commandes en lignes texte dans stg.lignes_brut / paiements_brut / avis_brut
     (le staging est vidé à chaque lot) ; batch_id = « S2- » + nom du fichier, donc rejouer un fichier = même lot ;
  3. SSIS + IA : DTExec Incremental_validation.dtsx (début du lot, validation R1-R7, rejets)
     → python gardien_ia.py scorer (R8 : quarantaine des commandes atypiques)
     → DTExec Incremental.dtsx (dimensions, faits, contrôle de bouclage, traitement du cube) ;
  4. temps réel : envoi en masse (bulk) des événements validés du lot dans Elasticsearch (index olist-commandes-live)
     et des rejets dans olist-rejets-live (les mises en quarantaine R8 y figurent avec regle = « R8 ») ;
     détail R8 (score, famille, version du modèle, statistiques du lot) dans olist-r8-quarantaines / olist-r8-lots ;
  5. fichier déplacé dans archive/ (succès) ou error/ (échec, rejouable en le reposant dans landing/orders).
Usage : python scripts/listener.py      (traite d'abord les fichiers déjà présents, puis surveille)
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from elasticsearch import Elasticsearch, helpers
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from commun import ARCHIVE, ERREUR, ES_URL, LANDING, connexion, executer_paquet
import qualite_es

INDEX, INDEX_REJETS = "olist-commandes-live", "olist-rejets-live"
es = Elasticsearch(ES_URL, request_timeout=30)

MAPPING = {"properties": {
    "@timestamp": {"type": "date", "format": "strict_date_optional_time||yyyy-MM-dd HH:mm:ss"},
    "order_id": {"type": "keyword"}, "type_evenement": {"type": "keyword"}, "statut": {"type": "keyword"},
    "etat": {"type": "keyword"}, "ville": {"type": "keyword"}, "categorie": {"type": "keyword"},
    "vendeur": {"type": "keyword"}, "ca": {"type": "double"}, "frais_port": {"type": "double"},
    "nb_articles": {"type": "integer"}, "en_retard": {"type": "boolean"}, "jours_retard": {"type": "integer"},
    "date_achat": {"type": "date", "format": "strict_date_optional_time||yyyy-MM-dd HH:mm:ss"},
    "date_estimee": {"type": "date", "format": "strict_date_optional_time||yyyy-MM-dd HH:mm:ss"},
    "date_livraison": {"type": "date", "format": "strict_date_optional_time||yyyy-MM-dd HH:mm:ss"},
    "batch_id": {"type": "keyword"}}}
MAPPING_REJETS = {"properties": {"@timestamp": {"type": "date", "format": "strict_date_optional_time||yyyy-MM-dd HH:mm:ss"},
                                 "batch_id": {"type": "keyword"}, "regle": {"type": "keyword"},
                                 "motif": {"type": "text"}, "cle": {"type": "keyword"}}}


def preparer_index() -> None:
    for nom, m in [(INDEX, MAPPING), (INDEX_REJETS, MAPPING_REJETS)]:
        if not es.indices.exists(index=nom):
            es.indices.create(index=nom, mappings=m)


def iso(d):
    """Date locale (Africa/Tunis) -> ISO 8601 avec décalage, pour que Kibana la place correctement."""
    return None if d is None else d.astimezone().isoformat(timespec="seconds")


def t(v):
    return None if v is None else str(v)


def extraire(chemin: Path, batch_id: str) -> int:
    """Aplatit le JSON dans les tables *_brut (texte brut, aucune règle appliquée ici)."""
    doc = json.loads(chemin.read_text(encoding="utf-8"))
    lignes, paiements, avis = [], [], []
    for cmd in doc["commandes"]:
        brut = json.dumps(cmd, ensure_ascii=False)[:4000]
        cli = cmd.get("customer") or {}
        for it in cmd.get("items") or []:
            lignes.append((batch_id, "S2_SIMULE", len(lignes) + 1, cmd.get("order_id"), t(it.get("order_item_id")),
                           cmd.get("order_status"), it.get("product_id"), it.get("product_category"), it.get("category_en"),
                           it.get("seller_id"), it.get("seller_city"), it.get("seller_state"), cli.get("customer_unique_id"),
                           t(cli.get("zip")), cli.get("city"), cli.get("state"), cmd.get("purchase_ts"), cmd.get("approved_ts"),
                           cmd.get("carrier_ts"), cmd.get("delivered_ts"), cmd.get("estimated_ts"), t(it.get("price")),
                           t(it.get("freight")), cmd.get("maj_ts"), brut))
        for p in cmd.get("payments") or []:
            paiements.append((batch_id, "S2_SIMULE", len(paiements) + 1, cmd.get("order_id"), t(p.get("payment_sequential")),
                              p.get("payment_type"), t(p.get("payment_installments")), t(p.get("payment_value")),
                              cmd.get("purchase_ts"), cmd.get("maj_ts"), brut))
        if cmd.get("review"):
            r = cmd["review"]
            avis.append((batch_id, "S2_SIMULE", len(avis) + 1, cmd.get("order_id"), t(r.get("review_score")),
                         r.get("review_ts"), brut))
    with connexion(autocommit=False) as cn:
        cur = cn.cursor()
        cur.execute("DELETE stg.lignes_brut; DELETE stg.paiements_brut; DELETE stg.avis_brut;")
        if lignes:
            cur.executemany("INSERT stg.lignes_brut VALUES (" + ",".join("?" * 25) + ")", lignes)
        if paiements:
            cur.executemany("INSERT stg.paiements_brut VALUES (" + ",".join("?" * 11) + ")", paiements)
        if avis:
            cur.executemany("INSERT stg.avis_brut VALUES (" + ",".join("?" * 7) + ")", avis)
        cn.commit()
    return len(lignes)


def publier(batch_id: str) -> tuple[int, int]:
    """Bulk vers Elasticsearch : un document par événement de commande validé, un par rejet."""
    with connexion() as cn:
        cmds = cn.execute("""
            SELECT order_id, order_status, MIN(customer_state), MIN(customer_city), MIN(product_category), MIN(seller_id),
                   SUM(price), SUM(freight), COUNT(*), MIN(purchase_ts), MIN(estimated_ts), MAX(delivered_ts), MAX(maj_ts)
            FROM stg.lignes WHERE batch_id = ? GROUP BY order_id, order_status""", batch_id).fetchall()
        rejets = cn.execute("SELECT rejet_id, regle, motif, cle, horodatage FROM etl.rejets WHERE batch_id = ?", batch_id).fetchall()
        quarantaine = []
        if cn.execute("SELECT OBJECT_ID('etl.quarantaine')").fetchone()[0] is not None:
            quarantaine = cn.execute("SELECT quarantaine_id, motif, order_id, horodatage, score_anomalie FROM etl.quarantaine "
                                     "WHERE batch_id = ?", batch_id).fetchall()
    maintenant = dt.datetime.now()
    actions = []
    for (oid, statut, etat, ville, cat, vend, ca, fp, n, achat, estimee, livraison, maj) in cmds:
        livree = statut == "delivered" and livraison is not None
        reference = livraison if livree else maintenant
        jours = (reference.date() - estimee.date()).days if estimee else 0
        type_ev = "livraison" if livree else "creation"
        actions.append({"_index": INDEX, "_id": f"{oid}-{type_ev}", "_source": {
            "@timestamp": iso(maj), "order_id": oid, "type_evenement": type_ev, "statut": statut,
            "etat": etat, "ville": ville, "categorie": cat, "vendeur": vend, "ca": float(ca), "frais_port": float(fp),
            "nb_articles": n, "en_retard": jours > 0, "jours_retard": max(jours, 0),
            "date_achat": iso(achat), "date_estimee": iso(estimee), "date_livraison": iso(livraison), "batch_id": batch_id}})
    for (rid, regle, motif, cle, h) in rejets:
        actions.append({"_index": INDEX_REJETS, "_id": str(rid), "_source": {
            "@timestamp": iso(h), "batch_id": batch_id, "regle": regle, "motif": motif, "cle": cle}})
    for (qid, motif, oid, h, score) in quarantaine:
        actions.append({"_index": INDEX_REJETS, "_id": f"R8-{qid}", "_source": {
            "@timestamp": iso(h), "batch_id": batch_id, "regle": "R8",
            "motif": f"Quarantaine IA (score {float(score):.3f}) : {motif}", "cle": oid}})
    helpers.bulk(es, actions, refresh=True)
    with connexion() as cn:                 # tableau de bord « Qualité IA » : quarantaines et statistiques du lot
        qualite_es.publier(es, cn, batch_id=batch_id)
    return len(cmds), len(rejets) + len(quarantaine)


def executer_lot(batch_id: str, fichier: Path) -> str:
    """Lot S2 déjà extrait dans stg.*_brut : validation R1-R7 (SSIS) → gardien IA R8 (Python) → chargement (SSIS).
    Lève RuntimeError à la première étape en échec ; renvoie le résumé R8."""
    code = executer_paquet("Incremental_validation.dtsx", batch_id=batch_id, fichier=str(fichier))
    if code != 0:
        raise RuntimeError(f"DTExec Incremental_validation.dtsx a renvoyé {code}")
    r8 = subprocess.run([sys.executable, str(Path(__file__).with_name("gardien_ia.py")), "scorer", batch_id],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r8.returncode != 0:
        raise RuntimeError(f"gardien_ia.py (R8) a échoué : {(r8.stderr or r8.stdout)[-1500:]}")
    code = executer_paquet("Incremental.dtsx", batch_id=batch_id)
    if code != 0:
        raise RuntimeError(f"DTExec Incremental.dtsx a renvoyé {code}")
    return (r8.stdout.splitlines() or ["R8 : aucune sortie"])[0]


def journal_echec(batch_id: str, fichier: str, message: str) -> None:
    with connexion() as cn:
        cn.execute("EXEC etl.p_debut_lot ?, 'S2_SIMULE', ?", batch_id, fichier)
        cn.execute("EXEC etl.p_echec_lot ?, ?", batch_id, message[:3900])


def traiter(chemin: Path) -> None:
    if chemin.suffix != ".json" or not chemin.exists():
        return
    time.sleep(0.2)
    batch_id = ("S2-" + chemin.stem)[:40]
    t0 = time.time()
    try:
        n = extraire(chemin, batch_id)
        print("   " + executer_lot(batch_id, chemin), flush=True)
        evts, rej = publier(batch_id)
        shutil.move(str(chemin), ARCHIVE / chemin.name)
        print(f"{dt.datetime.now():%H:%M:%S} {chemin.name}: {n} lignes lues, {evts} événements -> ES, "
              f"{rej} rejets et quarantaines R8 ; {time.time() - t0:.1f} s", flush=True)
    except Exception as e:  # noqa: BLE001 — le fichier part en erreur, le listener continue
        try:
            journal_echec(batch_id, str(chemin), str(e))
        except Exception:  # noqa: BLE001
            pass
        if chemin.exists():
            shutil.move(str(chemin), ERREUR / chemin.name)
        print(f"{dt.datetime.now():%H:%M:%S} ECHEC {chemin.name}: {e}", file=sys.stderr, flush=True)


class Gestionnaire(FileSystemEventHandler):
    def on_created(self, event):
        if not event.is_directory:
            traiter(Path(event.src_path))

    def on_moved(self, event):          # le simulateur renomme .part -> .json
        if not event.is_directory:
            traiter(Path(event.dest_path))


def main() -> None:
    for d in (LANDING, ARCHIVE, ERREUR):
        d.mkdir(parents=True, exist_ok=True)
    preparer_index()
    for f in sorted(LANDING.glob("*.json")):
        traiter(f)
    obs = Observer()
    obs.schedule(Gestionnaire(), str(LANDING), recursive=False)
    obs.start()
    print(f"Listener actif sur {LANDING}", flush=True)
    try:
        while True:
            time.sleep(1)
    finally:
        obs.stop()
        obs.join()


if __name__ == "__main__":
    main()

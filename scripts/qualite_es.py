"""R8 — publication de la qualité des données dans Elasticsearch (tableau de bord Kibana « Qualité IA »).

Deux index :
  olist-r8-quarantaines : une commande mise en quarantaine (score, famille, motif, version du modèle, décision) ;
  olist-r8-lots         : un lot jugé par le gardien (commandes jugées, en quarantaine, version, seuil).
Les identifiants des documents sont ceux de SQL Server (quarantaine_id, batch_id) : republier = mettre à jour.

Appelé par le listener après chaque lot, par gardien_ia.py après une décision ou une libération, et en entier par
elastic/creer_dashboard_qualite.py (resynchronisation complète).
"""
from __future__ import annotations

INDEX_Q, INDEX_L = "olist-r8-quarantaines", "olist-r8-lots"
DATE = {"type": "date", "format": "strict_date_optional_time||yyyy-MM-dd HH:mm:ss"}
MAPPINGS = {
    INDEX_Q: {"properties": {"@timestamp": DATE, "quarantaine_id": {"type": "long"}, "batch_id": {"type": "keyword"},
                             "order_id": {"type": "keyword"}, "score": {"type": "double"}, "famille": {"type": "keyword"},
                             "motif": {"type": "text"}, "version_modele": {"type": "keyword"}, "nb_lignes": {"type": "integer"},
                             "decision": {"type": "keyword"}, "decide_le": DATE, "libere_le": DATE}},
    INDEX_L: {"properties": {"@timestamp": DATE, "batch_id": {"type": "keyword"}, "commandes": {"type": "integer"},
                             "commandes_jugees": {"type": "integer"}, "en_quarantaine": {"type": "integer"},
                             "taux_quarantaine": {"type": "double"}, "version_modele": {"type": "keyword"},
                             "seuil": {"type": "double"}}},
}


def _iso(d):
    return None if d is None else d.astimezone().isoformat(timespec="seconds")


def preparer(es) -> None:
    for nom, m in MAPPINGS.items():
        if not es.indices.exists(index=nom):
            es.indices.create(index=nom, mappings=m)


def publier(es, cn, batch_id: str | None = None, order_id: str | None = None) -> int:
    """Publie la quarantaine et les statistiques R8 (d'un lot, d'une commande, ou tout si aucun filtre)."""
    from elasticsearch import helpers
    if cn.execute("SELECT OBJECT_ID('etl.quarantaine')").fetchone()[0] is None:
        return 0
    preparer(es)
    filtre, params = "", []
    if batch_id:
        filtre, params = " WHERE batch_id = ?", [batch_id]
    elif order_id:
        filtre, params = " WHERE order_id = ?", [order_id]
    actions = []
    for (qid, h, b, oid, score, famille, motif, version, n, decision, decide_le, libere_le) in cn.execute(
            "SELECT quarantaine_id, horodatage, batch_id, order_id, score_anomalie, famille, motif, version_modele, nb_lignes, "
            "decision, decide_le, libere_le FROM etl.quarantaine" + filtre, *params).fetchall():
        actions.append({"_index": INDEX_Q, "_id": str(qid), "_source": {
            "@timestamp": _iso(h), "quarantaine_id": qid, "batch_id": b, "order_id": oid, "score": float(score),
            "famille": famille, "motif": motif, "version_modele": version, "nb_lignes": n,
            "decision": decision or "En attente", "decide_le": _iso(decide_le), "libere_le": _iso(libere_le)}})
    if not order_id and cn.execute("SELECT OBJECT_ID('etl.r8_lots')").fetchone()[0] is not None:
        for (b, h, c, j, q, version, seuil) in cn.execute(
                "SELECT batch_id, horodatage, commandes, commandes_jugees, en_quarantaine, version_modele, seuil FROM etl.r8_lots"
                + (" WHERE batch_id = ?" if batch_id else ""), *params).fetchall():
            actions.append({"_index": INDEX_L, "_id": b, "_source": {
                "@timestamp": _iso(h), "batch_id": b, "commandes": c, "commandes_jugees": j, "en_quarantaine": q,
                "taux_quarantaine": q / j if j else 0.0, "version_modele": version, "seuil": float(seuil)}})
    if actions:
        helpers.bulk(es, actions, refresh=True)
    return len(actions)


def publier_sans_erreur(**filtre) -> None:
    """Pour gardien_ia.py : met Kibana à jour si Elasticsearch tourne, sans jamais bloquer la commande."""
    try:
        from elasticsearch import Elasticsearch
        from commun import ES_URL, connexion
        es = Elasticsearch(ES_URL, request_timeout=10)
        with connexion() as cn:
            publier(es, cn, **filtre)
    except Exception as e:      # noqa: BLE001 — Elasticsearch arrêté : la décision SQL reste enregistrée
        print(f"(Kibana non mis à jour : {type(e).__name__} ; relancer elastic/creer_dashboard_qualite.py plus tard)")

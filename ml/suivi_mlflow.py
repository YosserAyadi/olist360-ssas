"""Suivi des versions du gardien R8 avec MLflow (facultatif : sans MLflow installé, rien n'est journalisé).

Base de suivi locale : ml/mlflow.db (SQLite), artefacts dans ml/mlartifacts/, expérience « olist360-r8 ».
Interface : mlflow ui --backend-store-uri sqlite:///ml/mlflow.db      puis http://127.0.0.1:5000
"""
from __future__ import annotations

import os
import re
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")     # aucun envoi de statistiques d'usage
os.environ.setdefault("DO_NOT_TRACK", "true")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

RACINE = Path(__file__).resolve().parents[1]
EXPERIENCE = "olist360-r8"
BASE = RACINE / "ml" / "mlflow.db"
ARTEFACTS = RACINE / "ml" / "mlartifacts"


def _mlflow():
    try:
        import mlflow
    except ImportError:
        print("MLflow non installé : suivi ignoré (pip install mlflow).")
        return None
    mlflow.set_tracking_uri("sqlite:///" + BASE.as_posix())
    if mlflow.get_experiment_by_name(EXPERIENCE) is None:
        ARTEFACTS.mkdir(parents=True, exist_ok=True)
        mlflow.create_experiment(EXPERIENCE, artifact_location=ARTEFACTS.as_uri())
    mlflow.set_experiment(EXPERIENCE)
    return mlflow


def nom_metrique(texte: str) -> str:
    """MLflow n'accepte que lettres, chiffres, _ - . / et espace."""
    t = texte.replace("×", "x").replace("÷", "div").replace("é", "e").replace("è", "e").replace("à", "a")
    return re.sub(r"[^0-9A-Za-z_\-./ ]", "_", t)


def journaliser(nom_run: str, params: dict, metriques: dict, tags: dict, fichiers: list[Path] = ()) -> str | None:
    mlflow = _mlflow()
    if mlflow is None:
        return None
    with mlflow.start_run(run_name=nom_run) as run:
        mlflow.log_params({k: str(v)[:500] for k, v in params.items()})
        mlflow.log_metrics({nom_metrique(k): float(v) for k, v in metriques.items() if v is not None})
        mlflow.set_tags(tags)
        for f in fichiers:
            if Path(f).exists():
                mlflow.log_artifact(str(f))
    print(f"MLflow : run « {nom_run} » journalisé dans {BASE.relative_to(RACINE)}")
    return run.info.run_id


def version_deja_journalisee(version: str) -> bool:
    mlflow = _mlflow()
    if mlflow is None:
        return True
    runs = mlflow.search_runs(experiment_names=[EXPERIENCE], filter_string=f"tags.version = '{version}' and tags.type = 'entrainement'")
    return len(runs) > 0


def journaliser_paquet(paquet: dict, chemin: Path, promu: bool, extra_metriques: dict | None = None,
                       extra_params: dict | None = None) -> str | None:
    """Journalise une version du modèle à partir de son paquet joblib (paramètres, évaluation par injection, fichier)."""
    ev = paquet.get("evaluation", {})
    metriques = {"seuil": paquet["seuil"], "fausses_alertes": ev.get("fausses_alertes")}
    for ligne in ev.get("injection", []):
        complet = next((v for k, v in ligne.items() if "enveloppe" in k), None)
        if complet is not None:
            metriques["detection/" + ligne["Erreur injectée"]] = float(str(complet).rstrip("%").strip()) / 100
    metriques.update(extra_metriques or {})
    params = {"version": paquet["version"], "source": paquet.get("source"), "familles": paquet.get("familles"),
              "part_quarantaine": paquet.get("part_quarantaine"),
              "nb_commandes_entrainement": paquet.get("nb_commandes_entrainement"),
              "parent": paquet.get("parent", "-"), "decisions": paquet.get("decisions", "-")}
    params.update(extra_params or {})
    tags = {"version": paquet["version"], "type": "entrainement", "promu": str(promu)}
    return journaliser(f"{paquet['version']} - entrainement", params, metriques, tags, [chemin])

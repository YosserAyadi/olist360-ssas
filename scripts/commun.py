"""Fonctions communes : chemins, connexion SQL Server, journal des lots."""
from __future__ import annotations

import datetime as dt
import os
import subprocess
from pathlib import Path

import pyodbc

RACINE = Path(__file__).resolve().parents[1]
DATA = RACINE / "data"
LANDING = RACINE / "landing" / "orders"
ARCHIVE = RACINE / "archive"
ERREUR = RACINE / "error"
SERVEUR = os.environ.get("OLIST_SQL", r".\SQL2025")
BASE = "Olist360DW"
DTEXEC = r"C:\Program Files\Microsoft SQL Server\170\DTS\Binn\DTExec.exe"
ES_URL = os.environ.get("OLIST_ES", "http://localhost:9200")


def connexion(autocommit: bool = True) -> pyodbc.Connection:
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={SERVEUR};DATABASE={BASE};"
        "Trusted_Connection=yes;TrustServerCertificate=yes",
        autocommit=autocommit,
    )


def nouveau_batch(prefixe: str) -> str:
    return f"{prefixe}-{dt.datetime.now():%Y%m%d-%H%M%S-%f}"[:40]


def executer_paquet(paquet: str, **variables: str) -> int:
    """Exécute un paquet SSIS (.dtsx) avec DTExec ; renvoie le code retour (0 = succès)."""
    cmd = [DTEXEC, "/F", str(RACINE / "ssis" / paquet)]
    for k, v in variables.items():
        cmd += ["/SET", rf"\Package.Variables[User::{k}].Properties[Value];{v}"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="cp850", errors="replace")
    if res.returncode != 0:
        print(res.stdout[-3000:])
    return res.returncode

"""S3 — API de taux de change Frankfurter (BCE) : 1 BRL en EUR, une valeur par jour.

Usage : python scripts/api_change.py            -> historique 2016-09-01 .. aujourd'hui (chargement initial)
        python scripts/api_change.py --jour      -> taux du jour seulement (appel quotidien d'APScheduler)
Week-ends et jours fériés : pas de taux publié -> on reprend le dernier taux connu (origine = REPORT).
Écrit data/ref/taux_change.csv et charge stg.taux_change (MERGE, rejouable).
"""
from __future__ import annotations

import csv
import datetime as dt
import sys

import requests

from commun import DATA, connexion

API = "https://api.frankfurter.dev/v1"
DEBUT = dt.date(2016, 9, 1)


def lire_api(debut: dt.date, fin: dt.date) -> dict[dt.date, float]:
    r = requests.get(f"{API}/{debut}..{fin}", params={"from": "BRL", "to": "EUR"}, timeout=60)
    r.raise_for_status()
    return {dt.date.fromisoformat(d): v["EUR"] for d, v in r.json()["rates"].items()}


def completer(taux: dict[dt.date, float], debut: dt.date, fin: dt.date) -> list[tuple]:
    lignes, dernier, j = [], None, debut
    connus = sorted(taux)
    # taux connu juste avant le début (si le début tombe un week-end)
    dernier = next((taux[d] for d in reversed(connus) if d <= debut), taux[connus[0]])
    while j <= fin:
        if j in taux:
            dernier, origine = taux[j], "API"
        else:
            origine = "REPORT"
        lignes.append((j, dernier, origine))
        j += dt.timedelta(days=1)
    return lignes


def main() -> None:
    fin = dt.date.today()
    debut = fin - dt.timedelta(days=7) if "--jour" in sys.argv else DEBUT
    lignes = completer(lire_api(debut - dt.timedelta(days=7), fin), debut, fin)
    if "--jour" not in sys.argv:
        (DATA / "ref").mkdir(parents=True, exist_ok=True)
        with open(DATA / "ref" / "taux_change.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["date_taux", "brl_eur", "origine"])
            w.writerows(lignes)
    with connexion() as cn:
        cur = cn.cursor()
        cur.fast_executemany = True
        cur.execute("CREATE TABLE #t (date_taux date, brl_eur decimal(10,6), origine varchar(20))")
        cur.executemany("INSERT #t VALUES (?,?,?)", lignes)
        cur.execute("""MERGE stg.taux_change AS c USING #t AS s ON c.date_taux = s.date_taux
                       WHEN MATCHED THEN UPDATE SET brl_eur = s.brl_eur, origine = s.origine
                       WHEN NOT MATCHED THEN INSERT VALUES (s.date_taux, s.brl_eur, s.origine);""")
    n_api = sum(1 for l in lignes if l[2] == "API")
    print(f"taux_change : {len(lignes)} jours ({n_api} publiés, {len(lignes) - n_api} reportés) "
          f"du {lignes[0][0]} au {lignes[-1][0]}")


if __name__ == "__main__":
    main()

"""S4 — API météo Open-Meteo : précipitations journalières (mm) par État brésilien.

Un point par État = sa capitale (stg.ref_etats). Une valeur par État et par jour.
Usage : python scripts/api_meteo.py           -> historique 2016-09-01 .. 2018-12-31 (archive ERA5)
        python scripts/api_meteo.py --recent  -> 7 derniers jours + aujourd'hui (appel horaire d'APScheduler)
Écrit data/ref/meteo.csv (historique) et charge stg.meteo (MERGE, rejouable).
"""
from __future__ import annotations

import csv
import sys

import requests

from commun import DATA, connexion

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
PREVISION = "https://api.open-meteo.com/v1/forecast"


def etats() -> list[tuple]:
    with connexion() as cn:
        return [tuple(r) for r in cn.execute("SELECT etat, latitude, longitude FROM stg.ref_etats ORDER BY etat")]


def lire(refs: list[tuple], recent: bool) -> list[tuple]:
    params = {
        "latitude": ",".join(str(r[1]) for r in refs),
        "longitude": ",".join(str(r[2]) for r in refs),
        "daily": "precipitation_sum",
        "timezone": "America/Sao_Paulo",
    }
    if recent:
        url, params["past_days"], params["forecast_days"] = PREVISION, 7, 1
    else:
        url, params["start_date"], params["end_date"] = ARCHIVE, "2016-09-01", "2018-12-31"
    r = requests.get(url, params=params, timeout=180)
    r.raise_for_status()
    lignes = []
    for (etat, _, _), bloc in zip(refs, r.json()):
        for jour, mm in zip(bloc["daily"]["time"], bloc["daily"]["precipitation_sum"]):
            if mm is not None:
                lignes.append((etat, jour, round(float(mm), 2)))
    return lignes


def main() -> None:
    recent = "--recent" in sys.argv
    lignes = lire(etats(), recent)
    if not recent:
        (DATA / "ref").mkdir(parents=True, exist_ok=True)
        with open(DATA / "ref" / "meteo.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["etat", "date_meteo", "precipitation_mm"])
            w.writerows(lignes)
    with connexion() as cn:
        cur = cn.cursor()
        cur.fast_executemany = True
        cur.execute("CREATE TABLE #m (etat char(2), date_meteo date, precipitation_mm decimal(7,2))")
        cur.executemany("INSERT #m VALUES (?,?,?)", lignes)
        cur.execute("""MERGE stg.meteo AS c USING #m AS s ON c.etat = s.etat AND c.date_meteo = s.date_meteo
                       WHEN MATCHED THEN UPDATE SET precipitation_mm = s.precipitation_mm
                       WHEN NOT MATCHED THEN INSERT VALUES (s.etat, s.date_meteo, s.precipitation_mm);""")
    print(f"meteo : {len(lignes)} valeurs État×jour, {len({l[0] for l in lignes})} États, "
          f"du {min(l[1] for l in lignes)} au {max(l[1] for l in lignes)}")


if __name__ == "__main__":
    main()

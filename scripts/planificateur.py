"""APScheduler : rafraîchissement automatique des référentiels externes.

  * Frankfurter (S3) : quotidien à 07:00 (la BCE publie vers 16:00 CET ; le dernier taux connu couvre la journée)
  * Open-Meteo (S4)  : toutes les heures
Après chaque appel, le paquet SSIS Referentiels.dtsx recalcule les montants EUR et les précipitations, puis
retraite les partitions courantes du cube. Un premier passage est fait au démarrage.
Usage : python scripts/planificateur.py
"""
from __future__ import annotations

import datetime as dt
import subprocess
import sys

from apscheduler.schedulers.blocking import BlockingScheduler

from commun import RACINE, executer_paquet


def lancer(script: str, *args: str) -> None:
    res = subprocess.run([sys.executable, str(RACINE / "scripts" / script), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", cwd=RACINE / "scripts")
    print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {script} {' '.join(args)} -> {res.stdout.strip() or res.stderr.strip()[-300:]}", flush=True)
    code = executer_paquet("Referentiels.dtsx")
    print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} Referentiels.dtsx -> code {code}", flush=True)


def main() -> None:
    sch = BlockingScheduler(timezone="Africa/Tunis")
    sch.add_job(lancer, "cron", hour=7, minute=0, args=["api_change.py", "--jour"], id="taux_change",
                next_run_time=dt.datetime.now())
    sch.add_job(lancer, "interval", hours=1, args=["api_meteo.py", "--recent"], id="meteo",
                next_run_time=dt.datetime.now() + dt.timedelta(seconds=30))
    print("Planificateur démarré : taux de change quotidien (07:00), météo horaire", flush=True)
    sch.start()


if __name__ == "__main__":
    main()

"""Validation : rapprochement CSV source ↔ entrepôt ↔ cube, test de rejeu idempotent, cas testés à la main.
Écrit docs/resultats/validation.json. Usage : python scripts/validation.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd

from commun import ARCHIVE, DATA, RACINE, connexion, executer_paquet
from listener import executer_lot, extraire

RAW = DATA / "raw"
OUT = RACINE / "docs" / "resultats"


def sql1(q, *a):
    with connexion() as cn:
        return cn.execute(q, *a).fetchone()


def mdx(requete: str) -> float:
    ps = f""". '{RACINE}\\ssas\\amo.ps1'
$cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection('Data Source=localhost\\SQL2025MD;Catalog=Olist360'); $cn.Open()
$c = $cn.CreateCommand(); $c.CommandText = "{requete}"; $cs = $c.ExecuteCellSet(); [Console]::Write($cs.Cells[0].Value); $cn.Close()"""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True)
    return float(r.stdout.strip().replace(",", ".") or "nan")


def main() -> None:
    res = {"rapprochements": [], "rejeu": {}, "cas_manuels": []}
    # 1. rapprochement des totaux (historique S1 uniquement : lot S1-INITIAL)
    o = pd.read_csv(RAW / "olist_orders_dataset.csv", usecols=["order_id", "order_status"])
    it = pd.read_csv(RAW / "olist_order_items_dataset.csv", usecols=["order_id", "price"]).merge(o, on="order_id")
    ca_csv = round(it[~it.order_status.isin(["canceled", "unavailable"])].price.sum(), 2)
    n_csv = int((~it.order_status.isin(["canceled", "unavailable"])).sum())
    ca_dw, n_dw = sql1("SELECT SUM(ca), COUNT(*) FROM dw.F_Ventes WHERE batch_id = 'S1-INITIAL'")
    ca_tot = float(sql1("SELECT SUM(ca) FROM dw.F_Ventes")[0])
    ca_cube = mdx("SELECT [Measures].[CA] ON 0 FROM [Olist360]")
    pay_csv = round(pd.read_csv(RAW / "olist_order_payments_dataset.csv").payment_value.sum(), 2)
    pay_dw = float(sql1("SELECT SUM(valeur_payee) FROM dw.F_Paiement WHERE batch_id = 'S1-INITIAL'")[0])
    pay_cube = mdx("SELECT [Measures].[Valeur payée] ON 0 FROM [Olist360]")
    pay_tot = float(sql1("SELECT SUM(valeur_payee) FROM dw.F_Paiement")[0])
    rv = pd.read_csv(RAW / "olist_order_reviews_dataset.csv", usecols=["order_id"]).order_id.nunique()
    res["rapprochements"] = [
        {"controle": "CA commandes non annulées : CSV = ED (lot S1)", "source": ca_csv, "cible": float(ca_dw), "ok": abs(ca_csv - float(ca_dw)) < 0.01},
        {"controle": "Articles non annulés : CSV = ED (lot S1)", "source": n_csv, "cible": n_dw, "ok": n_csv == n_dw},
        {"controle": "CA total : ED = cube MOLAP", "source": ca_tot, "cible": ca_cube, "ok": abs(ca_tot - ca_cube) < 0.01},
        {"controle": "Valeur payée : CSV = ED (lot S1)", "source": pay_csv, "cible": pay_dw, "ok": abs(pay_csv - pay_dw) < 0.01},
        {"controle": "Valeur payée totale : ED = cube MOLAP", "source": pay_tot, "cible": pay_cube, "ok": abs(pay_tot - pay_cube) < 0.01},
        {"controle": "Commandes avec avis : CSV = staging (1 avis / commande, R1)", "source": int(rv),
         "cible": int(sql1("SELECT COUNT(*) FROM dw.F_Livraison WHERE nb_avis = 1")[0]), "ok": None},
    ]
    # 2. rejeu d'un lot déjà traité : aucun doublon
    fichier = sorted(ARCHIVE.glob("*.json"))[0]
    batch = ("S2-" + fichier.stem)[:40]
    avant = sql1("SELECT (SELECT COUNT(*) FROM dw.F_Ventes), (SELECT COUNT(*) FROM dw.F_Paiement), (SELECT COUNT(*) FROM dw.F_Livraison), (SELECT COUNT(*) FROM etl.rejets WHERE batch_id = ?)", batch)
    copie = RACINE / "landing" / "_rejeu.json"
    shutil.copy(fichier, copie)
    extraire(copie, batch)
    try:                                   # même enchaînement que le listener : R1-R7 → R8 → chargement
        executer_lot(batch, fichier); code = 0
    except RuntimeError as e:
        print(e); code = 1
    copie.unlink()
    apres = sql1("SELECT (SELECT COUNT(*) FROM dw.F_Ventes), (SELECT COUNT(*) FROM dw.F_Paiement), (SELECT COUNT(*) FROM dw.F_Livraison), (SELECT COUNT(*) FROM etl.rejets WHERE batch_id = ?)", batch)
    j = sql1("SELECT lignes_lues, lignes_chargees, lignes_rejetees, doublons_ecartes, controle_ok FROM etl.journal_lots WHERE batch_id = ?", batch)
    res["rejeu"] = {"fichier": fichier.name, "code_dtexec": code, "avant": list(avant), "apres": list(apres),
                    "identique": list(avant) == list(apres), "journal": [int(x) for x in j]}
    # 3. cas testés à la main : chaque anomalie injectée doit être dans etl.rejets
    with connexion() as cn:
        for regle, motif in cn.execute("SELECT regle, MIN(motif) FROM etl.rejets WHERE source = 'S2_SIMULE' GROUP BY regle ORDER BY regle").fetchall():
            n = cn.execute("SELECT COUNT(*) FROM etl.rejets WHERE source='S2_SIMULE' AND regle=?", regle).fetchone()[0]
            res["cas_manuels"].append({"regle": regle, "lignes": n, "exemple_motif": motif})
        res["bouclage_lots"] = [list(r) for r in cn.execute(
            "SELECT COUNT(*), SUM(lignes_lues), SUM(lignes_chargees), SUM(lignes_rejetees), SUM(doublons_ecartes), MIN(CAST(controle_ok AS int)) FROM etl.journal_lots WHERE statut='OK'")]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "validation.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()

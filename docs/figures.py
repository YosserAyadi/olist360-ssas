"""Figures du rapport : constellation, diagramme de classes (rétro-ingénierie), estimation du cube, flux,
graphiques Q1 à Q7 tracés à partir des résultats MDX du cube (docs/resultats/*.csv). Usage : python docs/figures.py"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

D = Path(__file__).parent
FIG, RES = D / "figures", D / "resultats"
FIG.mkdir(exist_ok=True)
BLEU, BLEU_CLAIR, VERT, VERT_CLAIR, GRIS, ENCRE = "#2a6fdb", "#e8effb", "#1f7a5a", "#e3f2ec", "#8a8f98", "#1d2129"
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#c9ccd1", "axes.labelcolor": ENCRE, "xtick.color": ENCRE, "ytick.color": ENCRE,
                     "axes.grid": True, "grid.color": "#eceef1", "grid.linewidth": 0.6, "axes.axisbelow": True})


def nombre(s: str) -> float:
    s = s.replace(" ", "").replace("\xa0", "").replace(" ", "").replace("%", "").replace(",", ".")
    return float(s) if s else 0.0


def lire(nom):
    with open(RES / f"{nom}.csv", encoding="utf-8-sig") as f:
        r = list(csv.reader(f, delimiter=";"))
    return r[0], r[1:]


def boite(ax, x, y, w, h, titre, lignes, fond, bord, titre_coul):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fond, ec=bord, lw=1.2))
    ax.text(x + w / 2, y + h - 0.22, titre, ha="center", va="top", fontsize=10.5, weight="bold", color=titre_coul)
    for i, l in enumerate(lignes):
        ax.text(x + 0.12, y + h - 0.62 - i * 0.3, l, ha="left", va="top", fontsize=8.3, color=ENCRE)


def lien(ax, a, b):
    ax.plot([a[0], b[0]], [a[1], b[1]], color=GRIS, lw=1, zorder=0)


def constellation():
    fig, ax = plt.subplots(figsize=(11, 7.4))
    ax.set_xlim(0, 15); ax.set_ylim(0, 10); ax.axis("off"); ax.grid(False)
    faits = {"F_Ventes": (5.6, 6.6, ["grain : article de commande", "CA, Frais_port, CA_EUR", "Nb_articles"]),
             "F_Livraison": (5.6, 3.6, ["grain : commande × vendeur", "Jours_retard, Délai_total", "Ind_retard, Note, Nb_avis",
                                         "Précipitations_mm"]),
             "F_Paiement": (5.6, 0.6, ["grain : ligne de paiement", "Valeur_payée, Valeur_payée_EUR", "Nb_échéances"])}
    dims = {"Temps": (0.5, 4.0, ["Jour → Mois → Trimestre → Année"]),
            "Produit": (11.0, 8.2, ["Produit → Catégorie (SCD1)"]),
            "Vendeur": (11.0, 6.4, ["Id_Vendeur, Ville, État (SCD1)"]),
            "Géographie": (11.0, 4.6, ["Ville → État → Région (SCD1)"]),
            "Client": (11.0, 2.8, ["Id_Client, Ville, État (SCD2)"]),
            "Profil_Livraison": (11.0, 1.0, ["Tranche retard × tranche pluie"]),
            "Paiement": (0.5, 0.8, ["Type de paiement (SCD1)"])}
    W, Hf, Wd, Hd = 3.4, 2.3, 3.5, 1.15
    for n, (x, y, l) in faits.items():
        boite(ax, x, y, W, Hf, n, l, BLEU_CLAIR, BLEU, "#183d7a")
    for n, (x, y, l) in dims.items():
        boite(ax, x, y, Wd, Hd, n, l, VERT_CLAIR, VERT, "#0f4a36")
    liens = {"F_Ventes": ["Temps", "Produit", "Vendeur", "Géographie", "Client"],
             "F_Livraison": ["Temps", "Vendeur", "Géographie", "Client", "Profil_Livraison"],
             "F_Paiement": ["Temps", "Paiement"]}
    for f, ds in liens.items():
        fx, fy = faits[f][0], faits[f][1] + Hf / 2
        for d in ds:
            dx, dy = dims[d][0], dims[d][1] + Hd / 2
            lien(ax, (fx + W, fy) if dx > fx else (fx, fy), (dx, dy) if dx > fx else (dx + Wd, dy))
    ax.text(7.5, 9.75, "Schéma en constellation Olist 360 — 3 faits, 7 dimensions (dont Temps, Vendeur, Géographie, Client conformes)",
            ha="center", fontsize=10, color=ENCRE)
    fig.savefig(FIG / "constellation.png", dpi=170, bbox_inches="tight"); plt.close(fig)


def classes():
    """Méthode data-driven : rétro-ingénierie des 4 sources → diagramme de classes global."""
    fig, ax = plt.subplots(figsize=(12.5, 8.4))
    ax.set_xlim(0, 17); ax.set_ylim(0, 11.4); ax.axis("off"); ax.grid(False)
    cl = {
        "Client": (0.3, 7.6, ["customer_id : str", "customer_unique_id : str", "zip_code_prefix : str(5)", "city : str", "state : str(2)"]),
        "Commande": (4.4, 7.2, ["order_id : str", "order_status : str", "purchase_ts : datetime", "approved_at : datetime",
                                "delivered_carrier : datetime", "delivered_customer : datetime", "estimated_delivery : datetime"]),
        "ArticleCommande": (8.8, 7.6, ["order_item_id : int", "price : decimal", "freight_value : decimal",
                                       "shipping_limit : datetime"]),
        "Produit": (13.0, 7.6, ["product_id : str", "category_name : str", "name_length (lenght)", "photos_qty, weight_g, dims"]),
        "Vendeur": (13.0, 4.3, ["seller_id : str", "zip_code_prefix : str(5)", "city : str", "state : str(2)"]),
        "Paiement": (4.4, 3.5, ["payment_sequential : int", "payment_type : str", "installments : int", "payment_value : decimal"]),
        "Avis": (0.3, 3.9, ["review_id : str", "review_score : 1..5", "comment_title / message", "creation_date : datetime"]),
        "Géolocalisation": (0.3, 0.3, ["zip_code_prefix : str(5)", "lat, lng : float", "city, state"]),
        "TraductionCatégorie": (13.0, 1.3, ["category_name : str", "category_name_english : str"]),
        "TauxChange (S3 API)": (8.8, 0.3, ["date : date", "BRL→EUR : decimal"]),
        "Météo (S4 API)": (4.4, 0.3, ["état : str(2)", "date : date", "precipitation_sum : mm"]),
        "CommandeSimulée (S2 JSON)": (8.8, 3.6, ["order_id, maj_ts, statut", "customer {…}", "items [ … ]", "payments [ … ]",
                                                  "review {…}"]),
    }
    W = 3.7
    pos = {}
    for n, (x, y, attrs) in cl.items():
        h = 0.55 + 0.3 * len(attrs)
        src = "(S" in n
        boite(ax, x, y, W, h, n, attrs, "#fff6e5" if src else BLEU_CLAIR, "#c98a00" if src else BLEU, ENCRE)
        pos[n] = (x, y, h)
    def c(n, cote):
        x, y, h = pos[n]
        return {"g": (x, y + h / 2), "d": (x + W, y + h / 2), "h": (x + W / 2, y + h), "b": (x + W / 2, y)}[cote]
    assoc = [("Client", "d", "Commande", "g", "1", "0..*"), ("Commande", "d", "ArticleCommande", "g", "1", "1..*"),
             ("ArticleCommande", "d", "Produit", "g", "0..*", "1"), ("ArticleCommande", "b", "Vendeur", "g", "0..*", "1"),
             ("Commande", "b", "Paiement", "h", "1", "1..*"), ("Commande", "g", "Avis", "h", "1", "0..*"),
             ("Client", "b", "Géolocalisation", "h", "0..*", "0..1"), ("Produit", "b", "TraductionCatégorie", "h", "0..*", "0..1"),
             ("Paiement", "b", "Météo (S4 API)", "h", "", ""), ("CommandeSimulée (S2 JSON)", "b", "TauxChange (S3 API)", "h", "", "")]
    for a, ca, b, cb, m1, m2 in assoc:
        p, q = c(a, ca), c(b, cb)
        ax.plot([p[0], q[0]], [p[1], q[1]], color=GRIS, lw=1, ls="-" if m1 else ":", zorder=0)
        if m1:
            ax.text(p[0] + (q[0] - p[0]) * 0.12, p[1] + (q[1] - p[1]) * 0.12 + 0.12, m1, fontsize=7.5, color="#5a5f68")
            ax.text(p[0] + (q[0] - p[0]) * 0.85, p[1] + (q[1] - p[1]) * 0.85 + 0.12, m2, fontsize=7.5, color="#5a5f68")
    ax.text(8.5, 11.2, "Diagramme de classes global (rétro-ingénierie des sources S1 à S4) — en orange : sources externes et flux",
            ha="center", fontsize=10, color=ENCRE)
    ax.text(8.5, -0.25, "Pointillés : liens non déclarés dans les sources, établis par l'ETL (État + date pour la météo, date d'achat pour le taux).",
            ha="center", fontsize=8, color="#5a5f68")
    fig.savefig(FIG / "diagramme_classes.png", dpi=170, bbox_inches="tight"); plt.close(fig)


def estimation_cube():
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.8), gridspec_kw={"width_ratios": [1.1, 1]})
    th, rem = 25 * 74 * 27, 11805
    ax = axs[0]
    ax.barh(["Cellules théoriques", "Cellules remplies"], [th, rem], color=[BLEU_CLAIR, BLEU], edgecolor=BLEU, height=0.5)
    for i, v in enumerate([th, rem]):
        ax.text(v + 600, i, f"{v:,}".replace(",", " "), va="center", fontsize=9)
    ax.set_title(f"Cube A : Mois (25) × Catégorie (74) × État (27)\ndensité mesurée = {rem / th:.1%} (< 40 % : cube épars)",
                 fontsize=9.5, loc="left")
    ax.set_xlim(0, th * 1.2); ax.grid(axis="y", visible=False)
    ax = axs[1]
    vals = [634 * 32951 * 96096 * 3095, 112101]
    ax.bar(["Théoriques", "Remplies"], vals, color=[BLEU_CLAIR, BLEU], edgecolor=BLEU, width=0.5)
    ax.set_yscale("log"); ax.set_ylabel("cellules (échelle log)")
    for i, v in enumerate(vals):
        ax.text(i, v * 2, f"{v:.1e}".replace("e+", " × 10^"), ha="center", fontsize=9)
    ax.set_title(f"Cube B : Jour × Produit × Client × Vendeur\ndensité ≈ {vals[1] / vals[0]:.0e}", fontsize=9.5, loc="left")
    ax.set_ylim(1e4, 1e17)
    fig.tight_layout(); fig.savefig(FIG / "estimation_cube.png", dpi=170); plt.close(fig)


def flux():
    fig, ax = plt.subplots(figsize=(12, 5.6))
    ax.set_xlim(0, 16); ax.set_ylim(0, 7.4); ax.axis("off"); ax.grid(False)
    def b(x, y, t, fond=BLEU_CLAIR, bord=BLEU, w=2.6, h=0.9):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.1", fc=fond, ec=bord, lw=1.1))
        ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=8.3, color=ENCRE)
        return (x, y, w, h)
    def f(a, c, lab=""):
        x1, y1 = a[0] + a[2], a[1] + a[3] / 2
        x2, y2 = c[0], c[1] + c[3] / 2
        ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="->", color=GRIS, lw=1.1))
        if lab:
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, lab, ha="center", fontsize=7, color="#5a5f68")
    src = "#fff6e5"; o = "#c98a00"
    s1 = b(0.2, 6.0, "S1 : 9 CSV Olist", src, o); s2 = b(0.2, 3.9, "S2 : JSON simulés\nlanding/orders", src, o)
    s3 = b(0.2, 1.9, "S3/S4 : API Frankfurter\net Open-Meteo", src, o)
    db = b(3.6, 6.0, "Databricks\nBronze → Silver → Gold"); ex = b(6.9, 6.0, "Export CSV Gold\n(4 fichiers)")
    wd = b(3.6, 3.9, "Listener watchdog\n(extraction → stg.*_brut)"); ap = b(3.6, 1.9, "APScheduler + Python\n(quotidien / horaire)")
    ssis = b(6.9, 3.4, "SSIS : Chargement_initial,\nIncremental, Referentiels\nR1-R7 · SCD · MERGE", w=2.8, h=1.5)
    dw = b(10.3, 3.8, "ED SQL Server\nOlist360DW (stg/dw/etl)", w=2.6)
    cube = b(13.2, 5.2, "Cube SSAS MOLAP\nOlist360", VERT_CLAIR, VERT); pbi = b(13.2, 6.4, "Power BI\n(Q1 à Q7)", VERT_CLAIR, VERT)
    es = b(10.3, 1.4, "Elasticsearch\nolist-commandes-live", VERT_CLAIR, VERT); kb = b(13.2, 1.4, "Kibana (Q8)\nrafraîch. 5 s", VERT_CLAIR, VERT)
    f(s1, db); f(db, ex, "Parquet/CSV"); f(s2, wd); f(s3, ap)
    ax.annotate("", (ssis[0] + 1.4, ssis[1] + 1.5), (ex[0] + 1.3, ex[1]), arrowprops=dict(arrowstyle="->", color=GRIS))
    f(wd, ssis, "DTExec"); f(ap, ssis, "staging")
    f(ssis, dw); ax.text(10.0, 4.55, "dimensions
puis faits", fontsize=7, color="#5a5f68", ha="center")
    ax.annotate("", (cube[0], cube[1] + 0.45), (dw[0] + dw[2], dw[1] + 0.6), arrowprops=dict(arrowstyle="->", color=GRIS))
    ax.text(12.95, 4.95, "XMLA Process", fontsize=7, color="#5a5f68", ha="center")
    ax.annotate("", (pbi[0] + 1.3, pbi[1]), (cube[0] + 1.3, cube[1] + cube[3]), arrowprops=dict(arrowstyle="->", color=GRIS))
    ax.annotate("", (es[0], es[1] + 0.45), (wd[0] + 1.3, wd[1]), arrowprops=dict(arrowstyle="->", color=GRIS, connectionstyle="arc3,rad=0.25"))
    ax.text(7.2, 1.3, "bulk (lot validé + rejets)", fontsize=7, color="#5a5f68")
    f(es, kb)
    ax.text(8, 0.35, "Chemin analytique (lot) : ED → cube MOLAP → Power BI      ·      Chemin temps réel : listener → Elasticsearch → Kibana",
            ha="center", fontsize=8.5, color=ENCRE)
    fig.savefig(FIG / "flux.png", dpi=170, bbox_inches="tight"); plt.close(fig)


def barres_h(nom, titre, fichier, col=1, n=None, fmt="{:,.0f}", couleur=BLEU, xlabel=""):
    h, rows = lire(nom)
    rows = [r for r in rows if not r[0].startswith("Inconnu")]
    rows = rows[:n] if n else rows
    lab = [r[0] if len(r[0]) < 34 else r[0][:12] + "…" for r in rows][::-1]
    val = [nombre(r[col]) for r in rows][::-1]
    fig, ax = plt.subplots(figsize=(7.6, 0.32 * len(rows) + 1.2))
    ax.barh(lab, val, color=couleur, height=0.62)
    for i, v in enumerate(val):
        ax.text(v, i, " " + fmt.format(v).replace(",", " "), va="center", fontsize=7.8, color=ENCRE)
    ax.set_title(titre, loc="left", fontsize=10); ax.set_xlabel(xlabel or h[col]); ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(val) * 1.18)
    fig.tight_layout(); fig.savefig(FIG / fichier, dpi=170); plt.close(fig)


def graphiques():
    # Q1 : CA par mois (2017-2018)
    h, rows = lire("Q1a_CA_par_mois")
    fig, ax = plt.subplots(figsize=(9, 3.6))
    x = [r[0] for r in rows]; y = [nombre(r[1]) / 1000 for r in rows]
    ax.plot(x, y, color=BLEU, lw=2, marker="o", ms=4)
    i = max(range(len(y)), key=y.__getitem__)
    ax.annotate(f"{x[i]} : {y[i]:,.0f} k BRL".replace(",", " "), (i, y[i]), (i - 6, y[i] * 1.02), fontsize=8, arrowprops=dict(arrowstyle="-", color=GRIS))
    ax.set_ylabel("CA (milliers de BRL)"); ax.set_title("Q1 — Évolution mensuelle du chiffre d'affaires (cube, 2017-2018)", loc="left", fontsize=10)
    ax.tick_params(axis="x", rotation=60, labelsize=7.5); ax.set_ylim(0, max(y) * 1.15)
    fig.tight_layout(); fig.savefig(FIG / "Q1_ca_mois.png", dpi=170); plt.close(fig)
    # Q1 bis : top 10 catégories, 2017 vs 2018 (barres groupées, légende)
    h, rows = lire("Q1b_CA_par_categorie_annee")
    fig, ax = plt.subplots(figsize=(8, 4.4))
    cats = [r[0] for r in rows][::-1]
    import numpy as np
    yy = np.arange(len(cats))
    ax.barh(yy + 0.2, [nombre(r[1]) / 1000 for r in rows][::-1], height=0.38, color="#9fbdf0", label=h[1])
    ax.barh(yy - 0.2, [nombre(r[2]) / 1000 for r in rows][::-1], height=0.38, color=BLEU, label=h[2])
    ax.set_yticks(yy, cats); ax.legend(frameon=False, loc="lower right"); ax.grid(axis="y", visible=False)
    ax.set_xlabel("CA (milliers de BRL)"); ax.set_title("Q1 — Top 10 des catégories par CA, 2017 et 2018", loc="left", fontsize=10)
    fig.tight_layout(); fig.savefig(FIG / "Q1_ca_categories.png", dpi=170); plt.close(fig)
    barres_h("Q2_categorie_dominante_par_etat", "Q2 — Catégorie dominante par État client (part du CA de l'État)",
             "Q2_categorie_etat.png", col=2, fmt="{:.1f} %", xlabel="part du CA de l'État (%)")
    barres_h("Q3a_delai_retard_par_etat", "Q3 — Taux de retard de livraison par État", "Q3_retard_etat.png", col=4,
             fmt="{:.1f} %", xlabel="taux de retard (%)")
    barres_h("Q3b_vendeurs_plus_en_retard", "Q3 — 10 vendeurs les plus en retard (≥ 100 livraisons)", "Q3_retard_vendeurs.png",
             col=3, fmt="{:.1f} %", xlabel="taux de retard (%)")
    # Q4
    h, rows = lire("Q4_note_selon_retard")
    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    ax.bar([r[0] for r in rows], [nombre(r[3]) for r in rows], color=BLEU, width=0.55)
    for i, r in enumerate(rows):
        ax.text(i, nombre(r[3]) + 0.06, r[3] + f"\n({r[1]} liv.)", ha="center", fontsize=7.8)
    ax.set_ylim(0, 5.2); ax.set_ylabel("note moyenne (1 à 5)"); ax.grid(axis="x", visible=False)
    ax.set_title("Q4 — Note moyenne selon le retard de livraison", loc="left", fontsize=10)
    fig.tight_layout(); fig.savefig(FIG / "Q4_note_retard.png", dpi=170); plt.close(fig)
    barres_h("Q5_modes_paiement", "Q5 — Valeur payée par mode de paiement (échéances moyennes en étiquette)",
             "Q5_paiement.png", col=2, fmt="{:,.0f} BRL", xlabel="valeur payée (BRL)")
    barres_h("Q6_top_vendeurs", "Q6 — 10 vendeurs au plus fort CA", "Q6_top_vendeurs.png", col=1, fmt="{:,.0f}", xlabel="CA (BRL)")
    # Q7
    h, rows = lire("Q7_pluie_et_retard")
    rows = [r for r in rows if r[0] != "Inconnue"]
    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    ax.bar([r[0] for r in rows], [nombre(r[3]) for r in rows], color=BLEU, width=0.55)
    for i, r in enumerate(rows):
        ax.text(i, nombre(r[3]) + 0.4, f"{r[3]}\n({r[1]} liv., {r[2]} mm)", ha="center", fontsize=7.6)
    ax.set_ylabel("taux de retard (%)"); ax.set_ylim(0, 27); ax.grid(axis="x", visible=False)
    ax.set_title("Q7 — Taux de retard selon les précipitations cumulées pendant le transport", loc="left", fontsize=10)
    fig.tight_layout(); fig.savefig(FIG / "Q7_pluie_retard.png", dpi=170); plt.close(fig)


if __name__ == "__main__":
    constellation(); classes(); estimation_cube(); flux(); graphiques()
    print(sorted(p.name for p in FIG.glob("*.png")))

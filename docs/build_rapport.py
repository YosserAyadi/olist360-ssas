"""Génère docs/Mini_rapport_projet_BI_Olist360.docx (structure du document « Mini rapport projet BI »).
Usage : python docs/build_rapport.py"""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

D = Path(__file__).parent
FIG = D / "figures"
PROF = {m["mesure"] + "|" + m["source"]: m["valeur"] for m in json.load(open(D / "profilage.json", encoding="utf-8"))["mesures"]}
VAL = json.load(open(D / "resultats" / "validation.json", encoding="utf-8"))
BLEU = RGBColor(0x1F, 0x4E, 0x9A)

doc = Document()
for s in doc.sections:
    s.top_margin = s.bottom_margin = Cm(1.8)
    s.left_margin = s.right_margin = Cm(2)
st = doc.styles["Normal"]
st.font.name = "Calibri"; st.font.size = Pt(10.5)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
for n, taille in [("Heading 1", 15), ("Heading 2", 12.5), ("Heading 3", 11)]:
    doc.styles[n].font.size = Pt(taille); doc.styles[n].font.color.rgb = BLEU; doc.styles[n].font.name = "Calibri"


def P(texte, gras_debut=None, italique=False, taille=None, centre=False):
    p = doc.add_paragraph()
    if gras_debut:
        r = p.add_run(gras_debut); r.bold = True
    r = p.add_run(texte); r.italic = italique
    if taille:
        r.font.size = Pt(taille)
    if centre:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(4)
    return p


def puces(items):
    for it in items:
        p = doc.add_paragraph(style="List Bullet")
        if isinstance(it, tuple):
            r = p.add_run(it[0]); r.bold = True; p.add_run(it[1])
        else:
            p.add_run(it)
        p.paragraph_format.space_after = Pt(1)


def ombrer(cell, couleur):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), couleur)
    tcPr.append(sh)


def T(lignes, largeurs=None, taille=8.5):
    t = doc.add_table(rows=len(lignes), cols=len(lignes[0]))
    t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, l in enumerate(lignes):
        for j, v in enumerate(l):
            c = t.cell(i, j); c.text = ""
            r = c.paragraphs[0].add_run(str(v)); r.font.size = Pt(taille)
            if i == 0:
                r.bold = True; ombrer(c, "DCE6F4")
            if largeurs:
                c.width = Cm(largeurs[j])
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def F(nom, legende, largeur=16):
    doc.add_picture(str(FIG / nom), width=Cm(largeur))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph(); r = p.add_run(legende); r.italic = True; r.font.size = Pt(8.5)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def RES(texte):
    p = doc.add_paragraph(); p.paragraph_format.left_indent = Cm(0.4)
    r = p.add_run("Résultat obtenu. "); r.bold = True; r.font.color.rgb = RGBColor(0x1F, 0x7A, 0x5A)
    p.add_run(texte)


def H(t, n=1):
    doc.add_heading(t, n)


def f(x):
    return f"{x:,}".replace(",", " ")


# =============================== page de garde ===============================
for _ in range(3):
    doc.add_paragraph()
P("Mini rapport — Projet de Business Intelligence", taille=13, centre=True)
p = P("Olist 360", taille=30, centre=True); p.runs[0].bold = True; p.runs[0].font.color.rgb = BLEU
P("Système décisionnel du commerce en ligne Olist : ventes, livraisons, paiements, satisfaction et suivi en temps réel",
  taille=12, centre=True, italique=True)
doc.add_paragraph()
P("Réalisé par : [Nom Prénom] · [Nom Prénom] · [Nom Prénom]", taille=11, centre=True)
P("Module : Business Intelligence — T-IITWM", taille=11, centre=True)
P("Enseignantes : Faiza Ghozzi · [Nom de la seconde enseignante]", taille=11, centre=True)
P("Année universitaire 2026-2027", taille=11, centre=True)
doc.add_paragraph()
T([["Brique", "Technologie"],
   ["Historique (S1)", "Databricks Free Edition : profilage, Bronze → Silver → Gold, export CSV"],
   ["Staging, ED, journal ETL", "SQL Server 2025 Developer (instance SQL2025), base Olist360DW"],
   ["ETL", "SSIS (4 paquets .dtsx exécutés par DTExec) + procédures T-SQL"],
   ["Cube", "SSAS Multidimensionnel (MOLAP), instance SQL2025MD"],
   ["Temps réel", "Simulateur + listener watchdog → Elasticsearch 8.15 → Kibana (Q8)"],
   ["Référentiels", "APScheduler : API Frankfurter (BRL→EUR) et Open-Meteo (pluie par État)"],
   ["Restitution", "Power BI Desktop (cube), Kibana (flux)"]], [4.5, 11.5])
doc.add_page_break()

# =============================== 1 ===============================
H("1. Thématique, contexte et questions d'analyse")
H("Présentation d'Olist 360", 2)
P("Olist est une plateforme brésilienne de commerce en ligne qui met en relation de petits vendeurs avec les grandes places de "
  "marché. Le vendeur enregistre ses produits sur Olist, les clients commandent, puis le vendeur expédie la marchandise. "
  "Après la livraison, le client peut noter son achat.")
P("Notre projet, Olist 360, construit un système décisionnel qui donne une vue complète de cette activité : les ventes, les "
  "livraisons, les paiements et la satisfaction des clients. Les décideurs doivent savoir quels produits et quelles régions "
  "rapportent le plus, repérer les retards de livraison et mesurer leur effet sur la satisfaction.")
P("Les données viennent de quatre sources : le jeu public Olist (Kaggle, 9 fichiers CSV, environ 100 000 commandes de 2016 à "
  "2018) ; un simulateur de nouvelles commandes qui alimente le système en continu ; une API de taux de change (BRL vers EUR) ; "
  "une API météo par État brésilien. Le jeu Olist est figé : le simulateur et les API rendent le système « vivant », avec un "
  "rafraîchissement automatique des données et un suivi en temps réel.")
H("Objectif du projet : les 8 questions métier", 2)
T([["N°", "Question d'analyse", "Thème"],
   ["Q1", "Comment évolue le chiffre d'affaires par mois et par catégorie de produit ?", "Ventes"],
   ["Q2", "Quelles catégories et quels produits dominent, selon l'État du client ?", "Ventes"],
   ["Q3", "Quel est le délai moyen de livraison et le taux de retard, par État et par vendeur ?", "Livraison"],
   ["Q4", "La note moyenne baisse-t-elle quand le retard de livraison augmente ?", "Satisfaction"],
   ["Q5", "Quels modes de paiement et quelles échéances les clients utilisent-ils ?", "Paiement"],
   ["Q6", "Quels vendeurs sont les plus performants (chiffre d'affaires, retard, note) ?", "Vendeurs"],
   ["Q7", "Les précipitations influencent-elles les retards de livraison ?", "Météo"],
   ["Q8", "En temps réel : commandes par minute, CA du jour, dernières commandes en retard ?", "Suivi en direct"]],
  [1.2, 12, 2.8])
H("Matrice des besoins", 2)
T([["Question", "Temps", "Produit", "Client", "Vendeur", "Géographie", "Paiement", "Mesures"],
   ["Q1", "X", "X", "", "", "", "", "montant des ventes"],
   ["Q2", "", "X", "", "", "X", "", "montant des ventes"],
   ["Q3", "X", "", "", "X", "X", "", "délai de livraison, retard"],
   ["Q4", "", "", "", "", "", "", "note, jours de retard"],
   ["Q5", "X", "", "", "", "", "X", "valeur payée, nombre d'échéances"],
   ["Q6", "", "", "", "X", "", "", "montant, retard, note"],
   ["Q7", "X", "", "", "", "X", "", "retard, précipitations"],
   ["Q8", "X", "", "", "", "X", "", "nombre de commandes, montant"]],
  [1.5, 1.3, 1.4, 1.3, 1.5, 1.8, 1.6, 5.6], 8)

# =============================== 2 ===============================
H("2. Données sources et leur qualité")
H("Les 4 sources", 2)
T([["Source", "Nature", "Format", "Volume mesuré", "Fréquence", "Rôle"],
   ["S1 Olist (Kaggle)", "Historique, figée", "9 fichiers CSV",
    f"{f(PROF['commandes distinctes|orders'])} commandes, {f(PROF['lignes|order_items'])} articles, "
    f"{f(PROF['lignes|geolocation'])} lignes de géolocalisation (2016-2018)", "Chargement initial unique", "Base des faits et dimensions"],
   ["S2 Commandes simulées", "Flux d'événements", "JSON déposé dans landing/orders",
    "1 fichier toutes les 10 à 20 s, 5 à 20 commandes, 5 % d'anomalies injectées", "Continue (déclenche le listener)",
    "Rendre le système vivant, alimenter Q8"],
   ["S3 API taux de change", "Référentiel externe", "JSON (REST Frankfurter / BCE)",
    "3 750 jours (2 628 publiés, 1 122 reportés)", "Quotidienne (07:00)", "Convertir le CA de BRL en EUR"],
   ["S4 API météo", "Enrichissement", "JSON (REST Open-Meteo)", "23 004 valeurs État×jour (27 capitales, 2016-09 → 2018-12)",
    "Horaire (7 derniers jours)", "Effet des précipitations sur les retards"]],
  [2.6, 2.1, 2.5, 4.4, 2.2, 2.6], 8)
RES("les trois scripts d'extraction (scripts/api_change.py, api_meteo.py, simulateur.py) fonctionnent et chargent stg.taux_change, "
    "stg.meteo et le dossier landing/orders ; S1 est chargé dans Databricks (volume /Volumes/olist360/bronze/raw).")
H("Problèmes de qualité constatés (profilage Databricks, valeurs mesurées)", 2)
T([["Type", "Source", "Constat mesuré", "Effet", "Traitement", "Où"],
   ["Doublons", "S1 avis", f"{PROF['review_id présents plusieurs fois|order_reviews']} review_id répétés ; "
    f"{PROF[chr(99)+'ommandes ayant plus d' + chr(39) + 'un avis|order_reviews']} commandes avec plusieurs avis", "Note comptée deux fois",
    "R1 : une occurrence par commande (la plus récente)", "Databricks Silver"],
   ["", "S1 géolocalisation", f"{f(PROF['lignes|geolocation'])} lignes pour {f(PROF['préfixes postaux distincts|geolocation'])} préfixes "
    f"({f(PROF['lignes exactement répétées|geolocation'])} lignes identiques)", "Jointure qui multiplie les lignes",
    "Regroupement par préfixe (coordonnées moyennes)", "Databricks Silver"],
   ["", "S2", "Même commande déposée deux fois (injecté)", "CA doublé", "R1 : version la plus récente (maj_ts)", "SSIS / etl.p_valider"],
   ["Manquantes", "S1 produits", f"{PROF['produits sans catégorie|products']} produits sans catégorie", "Hors analyse par catégorie",
    "R2 : « Non renseignée »", "Databricks + SSIS"],
   ["", "S1 commandes", f"{f(PROF['date de livraison client vide|orders'])} livraisons et {PROF[chr(100)+'ate d' + chr(39) + 'approbation vide|orders']} approbations vides",
    "Délais incalculables", "Exclues de F_Livraison, gardées dans F_Ventes", "SSIS"],
   ["", "S1 avis", f"titre vide {f(PROF['titre vide|order_reviews'])}, commentaire vide {f(PROF['commentaire vide|order_reviews'])}",
    "Aucun", "Colonnes ignorées", "Databricks"],
   ["", "S3", "1 122 jours sans taux (week-ends, fériés)", "Conversion impossible", "Dernier taux connu (origine REPORT)", "api_change.py"],
   ["Formats", "S1", f"{f(PROF['préfixes < 5 chiffres si lus comme entiers|customers'])} préfixes clients < 10000 perdent leur zéro",
    "Jointures fausses", "R3 : 5 chiffres complétés par des zéros", "Databricks + SSIS"],
   ["", "S1", f"géolocalisation : {f(PROF['villes brutes distinctes|geolocation'])} villes brutes → "
    f"{f(PROF['villes distinctes après normalisation|geolocation'])} après normalisation", "Villes dupliquées",
    "Minuscules, sans accents", "Databricks + SSIS"],
   ["", "S1", "toutes les dates en texte", "Calculs impossibles", "R5 : conversion en datetime", "Databricks + SSIS"],
   ["", "S1", "2 colonnes product_*_lenght", "Confusion", "Renommage (…_length)", "Databricks"],
   ["Incohérences", "S1", "2 catégories sans traduction (pc_gamer, portateis_cozinha…)", "Libellé portugais seul",
    "Table de correspondance complétée", "Databricks"],
   ["", "S2", "Prix négatif, livraison avant achat, État « XX », date illisible (injectés)", "Mesures aberrantes",
    "R4, R5, R6, R7 : rejet", "SSIS / etl.rejets"]],
  [1.9, 2.0, 4.4, 2.3, 3.6, 2.2], 7.5)
RES("sur l'historique S1, les règles R4, R6 et R7 ne trouvent aucune ligne (0 prix ≤ 0, 0 livraison avant achat, 27 États valides) : "
    "les anomalies de ce type n'existent que dans le flux S2, où elles sont injectées et toutes rejetées (voir 4.4).")

# =============================== 3 ===============================
H("3. Modèle de données adopté")
H("3.1 Architecture en bus (Kimball) — justification", 2)
F("bus_kimball.png", "Figure 1 — Architecture en bus : data marts liés par des dimensions conformes", 14)
T([["Architecture", "Verdict pour ce projet"],
   ["Magasins indépendants", "Rejetée : pas de dimensions conformes, plusieurs versions de la vérité"],
   ["Bus de magasins de données", "Retenue"],
   ["Hub-and-spoke (Inmon)", "Trop lourde : entrepôt 3FN complet avant tout résultat"],
   ["Entrepôt centralisé", "Rejetée : long, coûteux, non incrémental"],
   ["Fédérée", "Rejetée : conçue pour fusionner des entrepôts existants, très complexe"]], [5, 11])
P("(1) Les dimensions conformes (Temps, Client, Vendeur, Géographie) relient les data marts Ventes, Livraison et Paiement. "
  "(2) L'approche est incrémentale : Ventes d'abord, puis les autres. (3) Elle donne des résultats rapidement. (4) Elle "
  "correspond à la constellation. Son point faible, une performance moindre sur les analyses multi-marts, est compensé par le cube MOLAP.",
  "Justification. ")
RES("les trois data marts partagent physiquement les mêmes tables dw.D_Temps, dw.D_Vendeur, dw.D_Geographie et dw.D_Client "
    "(clés de substitution communes), et le cube Olist360 les expose une seule fois pour ses 3 groupes de mesures.")
H("3.2 Cycle de vie d'un projet décisionnel", 2)
F("cycle_vie.png", "Figure 2 — Cycle de vie (Kimball) et réalisation dans Olist 360", 15)
T([["Étape du cycle", "Réalisation dans Olist 360"],
   ["Planification", "8 questions Q1–Q8, 4 sources, répartition des rôles"],
   ["Définition des besoins", "Méthode user-driven : matrices indicateurs × paramètres (3.3.1)"],
   ["Conception de l'architecture technique", "Bus Kimball, double chemin lot (MOLAP) / temps réel (Elasticsearch), figure 6"],
   ["Sélection / installation des produits", "SQL Server 2025 Developer, instance SSAS Multidimensionnelle ajoutée, Databricks, Docker Elastic"],
   ["Modélisation dimensionnelle", "Constellation 3 faits / 7 dimensions (figure 3)"],
   ["Conception physique", "Base Olist360DW, schémas stg / dw / etl / cube (3.3.3)"],
   ["Conception et développement ETL", "Databricks + 4 paquets SSIS + listener + APScheduler (partie 4)"],
   ["Modélisation / développement des applications BI", "Cube MOLAP, MDX Q1–Q7, Power BI, Kibana (partie 5)"],
   ["Déploiement", "Scripts rejouables : sql/*.sql, ssis/generer_paquets.ps1, ssas/construire_cube.ps1, docker-compose"],
   ["Maintenance / croissance", "Partitions « courante » retraitées à chaque lot, journal etl.journal_lots, rejouabilité"]], [6, 10])
H("3.3 Modélisation des entrepôts de données (multidimensionnelle)", 2)
P("On écarte la modélisation entité-relation, qui sert à éliminer la redondance pour l'OLTP. La modélisation multidimensionnelle "
  "organise les données en faits (mesures numériques de l'activité) et dimensions (axes d'analyse), ce qui correspond à la façon "
  "dont les décideurs posent leurs questions.")
H("3.3.1 Modélisation conceptuelle : schéma en constellation", 3)
P("Méthode guidée par les utilisateurs (user-driven).", "")
P("Chaque visualisation doit répondre à une question posée au départ. La méthode guidée par les données partirait des 9 fichiers "
  "et risquerait de produire des graphiques sans objectif. On garde toutefois le profilage dans Databricks (partie 2) pour vérifier "
  "que chaque besoin est réalisable.", "Pourquoi user-driven ? ")
P("Collecte des données et spécification des besoins.", "")
T([["Indicateur", "Besoin", "Question"],
   ["CA", "Analyser le chiffre d'affaires en fonction des années, mois, catégories, produits, villes, États et vendeurs pour les commandes non annulées", "Q1, Q2, Q6"],
   ["Retard", "Analyser le retard de livraison (jours) en fonction des années, mois, villes, États et vendeurs pour les commandes livrées", "Q3, Q6, Q7"],
   ["Note", "Analyser la note moyenne en fonction des années, mois, États, vendeurs et du retard pour les commandes ayant reçu un avis", "Q4, Q6"],
   ["Val_Paiem", "Analyser la valeur payée en fonction des années, mois et types de paiement pour les commandes payées", "Q5"]],
  [2.2, 11.5, 2.3])
P("Construction de la matrice — indicateurs et paramètres avec leur colonne Olist :", "")
T([["Sigle", "Signification", "Source Olist"],
   ["CA", "Chiffre d'affaires", "price (order_items)"],
   ["Retard", "Jours de retard de livraison", "order_delivered_customer_date − order_estimated_delivery_date"],
   ["Note", "Note de satisfaction", "review_score (order_reviews)"],
   ["Val_Paiem", "Valeur payée", "payment_value (order_payments)"],
   ["Année, Mois", "Niveaux de la date d'achat", "order_purchase_timestamp"],
   ["Catég", "Catégorie de produit", "product_category_name"],
   ["Id_Prod", "Produit", "product_id"],
   ["Ville, État", "Localisation du client", "customer_city, customer_state"],
   ["Id_Vend", "Vendeur", "seller_id"],
   ["Type_Paiem", "Mode de paiement", "payment_type"]], [2.6, 5.4, 8])
P("Matrice simplifiée (√ = l'indicateur s'analyse selon le paramètre) :", "")
T([["Param. / Indic.", "Année", "Mois", "Catég", "Id_Prod", "Ville", "État", "Id_Vend", "Type_Paiem"],
   ["CA", "√", "√", "√", "√", "√", "√", "√", ""],
   ["Retard", "√", "√", "", "", "√", "√", "√", ""],
   ["Note", "√", "√", "", "", "", "√", "√", ""],
   ["Val_Paiem", "√", "√", "", "", "", "", "", "√"]], [2.8, 1.5, 1.5, 1.5, 1.7, 1.5, 1.5, 1.7, 2.3])
P("Formalisation des besoins — faits et dimensions :", "")
T([["Fait", "Grain", "Mesures", "Dimensions"],
   ["F_Ventes", "un article de commande", "CA, Frais_port, CA_EUR, Nb_articles", "Temps, Produit, Géographie, Vendeur, Client"],
   ["F_Livraison", "une commande livrée × un vendeur", "Jours_retard, Délai_total, Ind_retard, Note, Nb_avis, Précipitations_mm",
    "Temps, Géographie, Vendeur, Client, Profil_Livraison"],
   ["F_Paiement", "une ligne de paiement", "Valeur_payée, Valeur_payée_EUR, Nb_échéances", "Temps, Paiement"]], [2.4, 3.4, 5.6, 4.6])
T([["Dimension", "Paramètres", "Hiérarchie", "SCD"],
   ["Temps", "Jour, Mois, Trimestre, Année", "Jour → Mois → Trimestre → Année", "générée"],
   ["Produit", "Id_Prod, Catég", "Produit → Catégorie", "Type 1"],
   ["Géographie", "Ville, État, Région", "Ville → État → Région", "Type 1"],
   ["Vendeur", "Id_Vend, ville, État", "–", "Type 1"],
   ["Client", "Id client unique, ville, État", "–", "Type 2 (localisation)"],
   ["Paiement", "Type_Paiem", "–", "Type 1"],
   ["Profil_Livraison", "tranche de retard, tranche de pluie", "– (dimension « junk »)", "statique"]], [3, 4.8, 5.4, 2.8])
F("constellation.png", "Figure 3 — Schéma multidimensionnel en constellation (complet)", 16)
P("le document cite une SCD de type 2 sur D_Client (4.3) sans que la constellation ne comporte de dimension Client. Nous l'avons "
  "ajoutée (version par changement de ville/État du customer_unique_id : 120 versions historiques créées). Nous avons aussi ajouté la "
  "dimension Profil_Livraison (tranches de retard × tranches de pluie) pour répondre à Q4 et Q7 dans le cube : un cube MOLAP ne "
  "peut pas utiliser une mesure (retard, pluie) comme axe sans la discrétiser.", "Écarts justifiés. ")
P("Méthode guidée par les données (data-driven) : rétro-ingénierie des sources.", "")
P("Nous avons lu les en-têtes, types et cardinalités des 9 CSV, la structure du JSON simulé et les réponses des deux API, pour "
  "reconstituer le diagramme de classes global des sources (figure 4). Il confirme que chaque besoin user-driven a une source : "
  "CA ← ArticleCommande.price, Retard ← Commande (dates livrée et estimée), Note ← Avis, Val_Paiem ← Paiement ; et il révèle deux "
  "liens absents des sources, que l'ETL doit construire : Commande ↔ Météo (État du client + dates de transport) et "
  "Commande ↔ TauxChange (date d'achat).")
F("diagramme_classes.png", "Figure 4 — Diagramme de classes global obtenu par rétro-ingénierie des sources S1 à S4", 16.5)
RES("les deux méthodes convergent : toutes les classes porteuses d'une mesure (ArticleCommande, Commande, Avis, Paiement) deviennent "
    "des faits ; Client, Produit, Vendeur, Géolocalisation deviennent des dimensions ; Géolocalisation n'est utile qu'agrégée par préfixe.")

H("3.3.2 Modélisation logique : choix MOLAP, SSAS Multidimensionnel et estimation du cube", 3)
P("Choix : MOLAP.", "")
puces(["Réponse très rapide grâce aux pré-agrégations : les 9 requêtes MDX Q1–Q7 répondent en 4 à 70 ms.",
       "Stockage compact des cubes épars (voir l'estimation).",
       "Volume modeste (112 650 articles), très en dessous du seuil de quelques Go où MOLAP se dégrade.",
       "Limites du MOLAP traitées : partition « historique » (date < 2019) + partition « courante » (flux S2) retraitée seule à la fin "
       "de chaque lot, et ProcessUpdate des dimensions, dans une seule transaction XMLA déclenchée par SSIS.",
       "Un cube MOLAP n'est pas temps réel : d'où le second chemin Elasticsearch / Kibana pour Q8."])
P("le serveur avait été installé avec SSAS en mode Tabular (ASSERVERMODE=TABULAR), qui ne fournit pas de cube MOLAP. "
  "Nous avons ajouté une seconde instance Analysis Services en mode Multidimensionnel, localhost\\SQL2025MD "
  "(scripts/install_ssas_md.ps1, code de sortie 0, mode vérifié par AMO : « Multidimensional »). SQL Server 2025 Developer remplace "
  "la version 2019 du document : même édition gratuite (développement et formation), déjà installée sur la machine.",
  "Installation. ")
P("Estimation du cube (cardinalités mesurées).", "")
T([["Cube", "Dimensions et cardinalités", "Cellules théoriques", "Cellules remplies", "Densité"],
   ["A. Cube analytique", "Mois (25) × Catégorie (74, dont « Non renseignée ») × État (27)", "49 950", "11 805 (mesuré)", "23,6 % → épars"],
   ["B. Grain le plus fin", "Jour (634) × Produit (32 951) × Client (96 096) × Vendeur (3 095)", "≈ 6,2 × 10¹⁵", "≤ 112 101", "≈ 1,8 × 10⁻¹¹"]],
  [3, 6.4, 2.4, 2.4, 1.8])
F("estimation_cube.png", "Figure 5 — Estimation du cube : cellules théoriques et remplies", 16)
RES("une base est éparse si moins de 40 % de ses cellules sont peuplées : le cube A (23,6 %) l'est, le cube B est quasi vide. SSAS ne "
    "stocke que les cellules non vides et 6 agrégations choisies (dont Mois × Catégorie × État = cube A). Taille réelle après "
    "traitement complet : 23,1 Mo (« quelques dizaines de Mo » confirmé), traitement complet en 8 s.")

H("3.3.3 Modélisation physique : SQL Server, SSAS, Elasticsearch", 3)
T([["Composant", "Technologie", "Rôle et objets créés"],
   ["Staging et ED relationnel", "SQL Server 2025 Developer, base Olist360DW (656 Mo alloués)",
    "stg (tables *_brut texte, tables typées, taux_change, meteo, geolocalisation, ref_etats), dw (7 dimensions, 3 faits, clés de "
    "substitution IDENTITY, membres -1, clés étrangères), etl (journal_lots, rejets, 7 procédures), cube (10 vues lues par SSAS)"],
   ["Cube MOLAP", "SSAS Multidimensionnel (SQL2025MD), base Olist360",
    "7 dimensions, hiérarchies Calendrier et Région-État-Ville, 3 groupes de mesures, 6 partitions, 6 agrégations, 7 mesures calculées MDX"],
   ["Flux temps réel", "Elasticsearch 8.15 (Docker, licence Basic)",
    "index olist-commandes-live (un document par événement de commande) et olist-rejets-live"]], [3.2, 4.4, 8.4])
doc.add_page_break()

# =============================== 4 ===============================
H("4. Traitements ETL développés")
H("4.1 Schéma des flux", 2)
F("flux.png", "Figure 6 — Flux de données : listener, SSIS, Databricks, SQL Server, SSAS, Elasticsearch", 16.5)
H("4.2 Stack technique et rôle de chaque outil", 2)
T([["Technologie", "Ce qu'elle fait dans le projet", "Gratuité"],
   ["Python 3.13 + pandas, requests", "Simulateur, appels d'API, listener, validation, figures", "Libre"],
   ["watchdog", "Listener : détecte un fichier dans landing/orders et déclenche l'ETL", "Libre"],
   ["APScheduler", "Frankfurter quotidien (07:00), Open-Meteo horaire, puis Referentiels.dtsx", "Libre"],
   ["Databricks Free Edition", "Profilage, nettoyage lourd Bronze → Silver → Gold, export CSV (job à 4 tâches)", "Gratuit, non commercial"],
   ["SQL Server 2025 Developer", "Staging, ED relationnel, journal ETL, procédures de transformation", "Gratuit hors production"],
   ["SSIS (DTExec 17, extension VS « Integration Services Projects »)", "Moteur ETL : 4 paquets, contraintes de précédence, OnError", "Gratuit"],
   ["SSAS Multidimensionnel", "Cube MOLAP (déployé par AMO, script XMLA versionné)", "Gratuit (Developer)"],
   ["Elasticsearch + Kibana 8.15 (Docker)", "Index temps réel + tableau de bord Q8 (rafraîchissement 5 s)", "Gratuit (Basic)"],
   ["Power BI Desktop", "Tableau de bord analytique connecté au cube", "Gratuit (Windows)"],
   ["Git", "Versionnement des scripts, paquets, XMLA", "Gratuit"]], [5.2, 8.4, 2.4])
H("4.3 Nettoyage, clés de substitution, ordre de chargement", 2)
T([["Règle", "Traitement", "Si échec", "Lignes S2 rejetées (test)"],
   ["R1", "Doublons sur (order_id, order_item_id) : version la plus récente (maj_ts)", "Doublon écarté et journalisé", "13"],
   ["R2", "Catégorie manquante → « Non renseignée »", "Corrigée", "610 produits S1 corrigés"],
   ["R3", "Préfixe postal sur 5 chiffres", "Corrigé", "—"],
   ["R4", "État en majuscules, parmi les 27 valides", "Rejet", "10"],
   ["R5", "Dates converties en datetime (style 120)", "Rejet si illisible", "7"],
   ["R6", "Prix ≤ 0", "Rejet (la commande entière)", "15"],
   ["R7", "Livraison antérieure à l'achat", "Rejet", "4"]], [1.3, 7.7, 3.6, 3.4])
P("Lookup des clés de substitution sur les dimensions (procédure etl.p_charger_faits) ; calcul des mesures : délai "
  "d'approbation (h), délai de transport, délai total, jours de retard, indicateur de retard, CA_EUR par le taux du jour (S3, "
  "dernier taux connu), précipitations cumulées sur la période de transport (S4). SCD Type 2 sur D_Client (fermeture de la "
  "version courante, insertion de la nouvelle), Type 1 sur les autres dimensions (MERGE).", "Transformations. ")
P("Dimensions d'abord, faits ensuite : contraintes de précédence SSIS « Début du lot → Valider → Charger les dimensions → "
  "Charger les faits → Fin du lot → Traiter le cube ». Un fait dont la dimension est introuvable pointe vers le membre « Inconnu » (-1).",
  "Ordre de chargement. ")
RES(f"Master.dtsx (chargement initial + traitement complet du cube) : DTSER_SUCCESS en 53 s. Entrepôt : 32 952 produits, 3 096 vendeurs, "
    f"4 296 villes, 95 540 versions client, 112 101 lignes F_Ventes, 97 811 F_Livraison, 103 886 F_Paiement (lot S1) ; 0 fait sur un membre -1.")
H("4.4 Rejouabilité et table des rejets", 2)
puces(["Chaque lot porte un batch_id (S1-INITIAL ou « S2- » + nom du fichier) enregistré dans etl.journal_lots.",
       "Chargement idempotent : MERGE sur la clé métier ; relancer un lot efface ses rejets puis le retraite.",
       "Le staging est vidé et rechargé à chaque lot ; un fichier en échec reste dans error/ et se rejoue en le reposant dans landing/orders.",
       "etl.rejets : batch_id, source, numéro de ligne, clé, règle violée, motif, contenu brut (JSON), horodatage.",
       "Contrôle systématique en fin de lot : lignes lues = chargées + rejetées + doublons écartés (sinon THROW → OnError → lot en ECHEC)."])
rj = VAL["rejeu"]; b = VAL["bouclage_lots"][0]
RES(f"rejeu du fichier {rj['fichier']} déjà chargé : DTExec code {rj['code_dtexec']}, comptes F_Ventes / F_Paiement / F_Livraison / rejets "
    f"identiques avant et après ({rj['avant']} → {rj['apres']}) ; journal du lot : {rj['journal'][0]} lues = {rj['journal'][1]} chargées "
    f"+ {rj['journal'][2]} rejetées + {rj['journal'][3]} doublons. Sur les {b[0]} lots réussis : {f(b[1])} lignes lues = {f(b[2])} chargées + "
    f"{b[3]} rejetées + {b[4]} doublons, contrôle OK pour tous. Les 4 fichiers en échec pendant l'arrêt d'Elasticsearch ont été rejoués sans doublon.")
H("4.5 Difficultés rencontrées et solutions", 2)
T([["Difficulté", "Solution"],
   ["SSAS installé en mode Tabular : pas de MOLAP possible", "Installation d'une seconde instance SSAS Multidimensionnelle (SQL2025MD) en ligne de commande"],
   ["Le module PowerShell SqlServer refuse l'édition « StandardDeveloper64 » de SQL Server 2025", "Utilisation des bibliothèques AMO / ADOMD 17 livrées avec SSMS 22"],
   ["Extension VS « Analysis Services Projects » absente", "Cube décrit en code (AMO) et exporté en XMLA (ssas/Olist360.xmla), redéployable"],
   ["Glisser-déposer instable dans le concepteur SSIS", "Paquets générés par le modèle objet SSIS 17 (ssis/generer_paquets.ps1), ouverts ensuite dans VS"],
   ["Tâche « Exécuter un processus » non créable par l'API", "Traitement du cube par une tâche « Exécuter SQL » envoyant une commande XMLA via le fournisseur MSOLAP"],
   ["Sommes du cube fausses (mesure tinyint : débordement)", "Type BigInt imposé aux mesures entières ; résultats rapprochés de SQL"],
   ["Simulateur : une commande créée et livrée dans le même fichier (rejetée en R1)", "Seules les commandes des fichiers précédents peuvent être livrées"],
   ["Kibana affichait 0 : dates envoyées sans fuseau (décalage UTC)", "Dates ISO 8601 avec décalage horaire dans le listener"],
   ["Import Kibana en erreur 500", "Versions de migration des objets enregistrés renseignées (Kibana 8.15)"],
   ["Mémoire (16 Go) et disque saturés : arrêt de Docker, plantage du moteur de Power BI",
    "Tas Elasticsearch réduit à 512 Mo, simulateur allégé (échantillon JSON), Elasticsearch arrêté pendant l'utilisation de Power BI"],
   ["Construction du rapport Power BI à la souris peu fiable", "Rapport décrit en fichiers (projet .pbip généré par powerbi/generer_pbip.py) ; "
    "Power BI exige une référence de connexion complète (type analysisServicesDatabaseLive) et expose les mesures de paiement sous "
    "« Paiement (Measures) », nom distinct de la dimension Paiement"]], [7, 9])
doc.add_page_break()

# =============================== 5 ===============================
H("5. Tableau de bord")
T([["Outil", "Source", "Questions couvertes"],
   ["Power BI Desktop (connexion directe au cube SSAS)", "Cube MOLAP Olist360", "Q1 à Q7"],
   ["Kibana (rafraîchissement automatique toutes les 5 secondes)", "Index Elasticsearch", "Q8"]], [7, 4.5, 4.5])
P("Chaque page Power BI ci-dessous est une capture du rapport powerbi/Olist360.pbip (connexion directe au cube MOLAP, une page "
  "par question, exporté en PDF : powerbi/Olist360_PowerBI.pdf). Le rapport est généré sous forme de projet Power BI par "
  "powerbi/generer_pbip.py, puis ouvert et exporté dans Power BI Desktop. Les captures incluent les commandes simulées de 2026 "
  "chargées par le flux temps réel ; les chiffres cités dans les interprétations portent sur l'historique 2016–2018 et ont été "
  "vérifiés par les requêtes MDX (ssas/mdx/*.mdx → docs/resultats/*.csv), d'où de légers écarts (taux de retard 6,9 % contre 6,7 %).", "Note. ")
Q = [("Q1 — Évolution du chiffre d'affaires par mois et par catégorie", ["Q1_ca_mois.png", "Q1_ca_categories.png"],
      "Le CA croît de 6,11 M BRL (2017, année complète) à 7,34 M BRL sur les seuls huit premiers mois de 2018. Le pic est novembre "
      "2017 (1,00 M BRL, Black Friday), puis 2018 se stabilise autour de 1 M BRL par mois. beleza_saude devient la première catégorie "
      "en 2018 (770 k BRL, +60 %), devant relogios_presentes et cama_mesa_banho. Septembre 2018 (1 article) marque la fin du jeu de données."),
     ("Q2 — Catégories dominantes selon l'État du client", ["Q2_categorie_etat.png"],
      "beleza_saude domine dans 15 États sur 27, relogios_presentes dans 6 (dont Rio de Janeiro), cama_mesa_banho à São Paulo "
      "(479 k BRL). La catégorie dominante ne pèse que 9 à 16 % du CA de chaque État : la demande est diversifiée."),
     ("Q3 — Délai moyen et taux de retard, par État et par vendeur", ["Q3_retard_etat.png", "Q3_retard_vendeurs.png"],
      "Délai moyen national : 12,4 jours, taux de retard 6,7 %. Le Nordeste est le plus en retard (Alagoas 21,3 %, Maranhão 17,4 %), "
      "São Paulo le moins (4,5 %, 8,7 jours). Les États du Nord ont des délais longs (26 à 27 jours) mais peu de retards : la date "
      "estimée y est plus prudente. Parmi les vendeurs ayant au moins 100 livraisons, le pire atteint 19,2 % de retard."),
     ("Q4 — La note baisse-t-elle quand le retard augmente ?", ["Q4_note_retard.png"],
      "Oui, nettement : 4,27 à l'heure, 3,27 avec 1 à 3 jours de retard, 2,10 avec 4 à 7 jours, puis environ 1,7 au-delà. Le premier "
      "jour de retard coûte déjà près d'un point de note."),
     ("Q5 — Modes de paiement et échéances", ["Q5_paiement.png"],
      "La carte de crédit représente 78,3 % de la valeur payée, avec 3,5 échéances en moyenne ; le boleto 17,9 % (toujours en une "
      "fois), les bons d'achat 2,4 % et la carte de débit 1,4 %."),
     ("Q6 — Vendeurs les plus performants", ["Q6_top_vendeurs.png"],
      "Le premier vendeur réalise 229,7 k BRL avec 10,5 % de retard et une note de 4,15. Le deuxième (223,8 k BRL) combine fort CA, "
      "4 % de retard et 4,18 : c'est le profil le plus performant. Le cinquième (188 k BRL) a la note la plus faible du top 10 (3,50)."),
     ("Q7 — Les précipitations influencent-elles les retards ?", ["Q7_pluie_retard.png"],
      "Le taux de retard passe de 1,7 % (transport sans pluie) à 3,6 % (10 à 50 mm) et 21,8 % (plus de 50 mm). Prudence : la pluie est "
      "cumulée sur toute la durée du transport ; un transport long accumule mécaniquement plus de pluie et a aussi plus de risque "
      "d'être en retard. La relation existe, mais elle mélange l'effet de la météo et celui de la durée ; une mesure en mm par jour de "
      "transport permettrait de les séparer.")]
for titre, figs, texte in Q:
    H(titre, 2)
    q = titre.split(" — ")[0]
    F(f"powerbi_{q.lower()}.png", q + " — page Power BI connectée au cube Olist360", 16.5)
    P(texte, "Interprétation. ")
H("Q8 — Suivi en direct (Kibana)", 2)
F("kibana_q8.png", "Q8 — Tableau de bord Kibana « Olist 360 — suivi en direct », rafraîchi toutes les 5 s", 16.5)
P("Le simulateur dépose un fichier toutes les 10 à 20 s ; chaque lot parcourt listener → SSIS → entrepôt → cube → Elasticsearch en "
  "7 à 13 s. Le tableau montre les commandes créées sur la dernière minute, le CA du jour (64 k BRL), les commandes créées aujourd'hui "
  "(361), les livraisons en retard (92), l'histogramme des événements par minute et les rejets par règle (R1 à R7).", "Interprétation. ")
H("Validation", 2)
T([["Contrôle", "Source", "Cible", "Résultat"]] +
  [[r["controle"], f"{r['source']:,.2f}".replace(",", " "), f"{r['cible']:,.2f}".replace(",", " "),
    "OK" if r["ok"] else ("écart expliqué" if r["ok"] is None else "ÉCART")] for r in VAL["rapprochements"]], [7.5, 3, 3, 2.5], 8)
P("les 1 352 commandes avec avis absentes de F_Livraison sont des commandes non livrées (annulées ou en cours), qui ne "
  "peuvent pas avoir de délai : c'est le traitement prévu en partie 2.", "Écart expliqué : ")
T([["Cas testé à la main", "Attendu", "Obtenu"]] +
  [[f"Anomalie {c['regle']} injectée", "ligne dans etl.rejets", f"{c['lignes']} lignes — « {c['exemple_motif'][:70]} »"] for c in VAL["cas_manuels"]] +
  [["Rejeu d'un fichier déjà chargé", "aucun doublon", "comptes identiques avant / après"],
   ["Elasticsearch arrêté pendant un lot", "fichier dans error/, lot ECHEC", "4 fichiers en error/, rejoués avec succès"],
   ["Résultats MDX vs SQL (Q7 forte pluie)", "même taux", "21,70 % dans les deux"]], [5.5, 4, 6.5], 8)
H("Limites et suggestions", 2)
T([["Ce qui n'a pas pu être fait", "Pourquoi", "Alternative / à faire"],
   ["Captures du concepteur SSIS / SSAS dans Visual Studio", "Paquets et cube générés par code", "Ouvrir ssis/*.dtsx dans VS ; pour le cube, "
    "installer l'extension « Analysis Services Projects » et importer la base Olist360 depuis le serveur"],
   ["Disque C: presque plein (1,2 Go)", "Disque virtuel Docker (46 Go) et fichier d'échange", "Projets déplacés sur D: ; libérer encore de l'espace (images Docker inutilisées, ISO SQL)"]],
  [4.5, 5, 6.5], 8)

out = D / "Mini_rapport_projet_BI_Olist360.docx"
doc.save(out)
print(out)

#!/usr/bin/env python3
"""Construit la présentation à partir de diapos.py (source unique) et des résultats mesurés.

  python3 construire_presentation.py png     (hôte)       schémas SVG -> PNG avec Edge (pour le .pptx)
  python  construire_presentation.py pptx    (conteneur)  presentation.pptx avec python-pptx (texte éditable,
                                                          graphiques natifs, notes de l'orateur)
  python3 construire_presentation.py pdf     (hôte)       presentation.pdf : version HTML 16:9 imprimée par Edge
  python3 construire_presentation.py notes   (hôte)       notes_orales.md
"""
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
PRES = ICI.parent
DOCS = PRES.parent
RES = DOCS / "rapport" / "resultats"
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(DOCS / "rapport" / "source"))
import construire  # noqa: E402  (valeurs mesurées et graphiques du rapport)
from diapos import DIAPOS  # noqa: E402

BLEU = (0x14, 0x32, 0x5C)


def resoudre(obj, v):
    if isinstance(obj, str):
        return re.sub(r"\{\{(\w+)\}\}", lambda m: str(v.get(m.group(1), f"[À MESURER : {m.group(1)}]")), obj)
    if isinstance(obj, list):
        return [resoudre(x, v) for x in obj]
    if isinstance(obj, tuple):
        return tuple(resoudre(x, v) for x in obj)
    if isinstance(obj, dict):
        return {k: resoudre(x, v) for k, x in obj.items()}
    return obj


def diapos():
    v = construire.valeurs()
    liste = resoudre(DIAPOS, v)
    t = 0
    for d in liste:
        d["debut"], t = t, t + d["duree"]
        d["fin"] = t
    return liste


def mmss(s):
    return f"{s // 60}:{s % 60:02d}"


def donnees_graphiques():
    """Valeurs brutes pour les graphiques natifs du .pptx."""
    g = {}
    an = construire.lire_json("analyses.json")
    if an:
        o = an["ordre"]["resultat"]["taux_colis_mal_ordonnes_pct"]
        g["ordre"] = (["Horodatage du terminal", "timeuuid de réception", "Lamport"],
                      [("% des colis mal ordonnés", [o["terminal"], o["timeuuid"], o["lamport"]])])
    resume = construire.dernier("panne_*_resume.csv")
    if resume:
        lignes = construire.lire_csv(resume)
        phases = sorted({l["phase"] for l in lignes})
        g["panne"] = ([p.split(". ", 1)[1] for p in phases],
                      [(niv, [next((float(l["taux_succes_pct"]) for l in lignes if l["phase"] == p and l["niveau"] == niv
                                    and l["operation"] == "ecriture"), 0.0) for p in phases]) for niv in ("ONE", "QUORUM", "ALL")])
    idx = construire.lire_json("index.json")
    if idx:
        g["index"] = (["Sans index (ALLOW FILTERING)", "Index SAI", "Table dédiée"],
                      [("Durée côté coordinateur (s)", [r["duree_coordinateur_ms"] / 1000 if r["ok"] else 0 for r in idx["cassandra"]])])
    return g


# ------------------------------------------------------------------ PNG (hôte)
def png():
    dossier = ICI / "img"
    dossier.mkdir(exist_ok=True)
    travail = construire.TRAVAIL / "png"
    travail.mkdir(parents=True, exist_ok=True)
    win = subprocess.run(["wslpath", "-w", str(travail)], capture_output=True, text=True, check=True).stdout.strip()
    for nom in ("architecture", "cassandra", "neo4j"):
        svg = DOCS / "modele" / f"{nom}.svg"
        l, h = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg.read_text()).groups()
        shutil.copy(svg, travail / f"{nom}.svg")
        (travail / f"{nom}.html").write_text(f'<html><body style="margin:0"><img src="{nom}.svg" width="{l}" height="{h}"></body></html>')
        subprocess.run([construire.EDGE, "--headless", "--disable-gpu", "--hide-scrollbars", f"--window-size={l},{h}",
                        "--force-device-scale-factor=2", f"--screenshot={win}\\{nom}.png", f"{win}\\{nom}.html"],
                       capture_output=True, timeout=120, cwd=travail)
        shutil.copy(travail / f"{nom}.png", dossier / f"{nom}.png")
        print("PNG :", dossier / f"{nom}.png")


# ------------------------------------------------------------------ PPTX (conteneur, python-pptx)
def pptx():
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt

    bleu = RGBColor(*BLEU)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    graph = donnees_graphiques()
    liste = diapos()

    def texte(s, x, y, w, h, lignes, taille=20, gras=False, couleur=None, puce=True):
        tf = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        tf.word_wrap = True
        for i, l in enumerate(lignes):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = ("• " if puce else "") + l
            p.font.size, p.font.bold = Pt(taille), gras
            p.space_after = Pt(10)
            if couleur:
                p.font.color.rgb = couleur
        return tf

    for n, d in enumerate(liste, 1):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if d.get("type") == "titre":
            fond = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(4.2))
            fond.fill.solid()
            fond.fill.fore_color.rgb = bleu
            fond.line.fill.background()
            texte(s, 0.8, 1.3, 11.5, 1.2, [d["titre"]], 54, True, RGBColor(255, 255, 255), False)
            texte(s, 0.8, 2.6, 11.5, 1.0, [d["sous_titre"]], 26, False, RGBColor(0xDB, 0xE7, 0xF7), False)
            texte(s, 0.8, 4.6, 11.5, 2.2, d["puces"], 18, False, RGBColor(0x33, 0x33, 0x33), False)
        else:
            texte(s, 0.5, 0.3, 12.3, 0.9, [d["titre"]], 30, True, bleu, False)
            barre = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.5), Inches(1.15), Inches(1.6), Inches(0.07))
            barre.fill.solid()
            barre.fill.fore_color.rgb = bleu
            barre.line.fill.background()
            large = not (d.get("image") or d.get("graphique") or d.get("code"))
            y = 1.5
            if d.get("tableau"):
                rangs, cols = len(d["tableau"]), len(d["tableau"][0])
                t = s.shapes.add_table(rangs, cols, Inches(0.5), Inches(y), Inches(12.3 if cols > 2 else 9.5),
                                       Inches(0.42 * rangs)).table
                t.first_row = bool(d.get("entete"))
                for i, rang in enumerate(d["tableau"]):
                    for j, val in enumerate(rang):
                        c = t.cell(i, j)
                        c.text = val
                        c.text_frame.paragraphs[0].font.size = Pt(15)
                if cols == 2:
                    t.columns[0].width, t.columns[1].width = Inches(1.0), Inches(8.5)
                y += 0.42 * rangs + 0.25
            if d.get("colonnes"):
                for k, (tete, items) in enumerate(d["colonnes"]):
                    x = 0.5 + k * 4.15
                    texte(s, x, y, 3.95, 0.6, [tete], 20, True, bleu, False)
                    texte(s, x, y + 0.7, 3.95, 3.8, items, 17)
                y += 4.6
            if d.get("puces"):
                texte(s, 0.5, y, 12.3 if large else 6.3, 5.6 - y, d["puces"], 20 if large else 18)
            if d.get("code"):
                tf = texte(s, 6.9, 1.6, 6.0, 1.8, d["code"].split("\n"), 15, False, None, False)
                for p in tf.paragraphs:
                    p.font.name = "Consolas"
            if d.get("image"):
                img = ICI / "img" / d["image"]
                if img.exists():
                    s.shapes.add_picture(str(img), Inches(6.9), Inches(1.5), width=Inches(6.0))
            if d.get("graphique") in graph:
                cats, series = graph[d["graphique"]]
                cd = CategoryChartData()
                cd.categories = cats
                for nom, vals in series:
                    cd.add_series(nom, vals)
                ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(6.9), Inches(1.5), Inches(6.0),
                                        Inches(4.6), cd).chart
                ch.has_legend = len(series) > 1
                if ch.has_legend:
                    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
                    ch.legend.include_in_layout = False
                plot = ch.plots[0]
                plot.has_data_labels = True
                plot.data_labels.font.size = Pt(11)
                plot.data_labels.number_format = '0.0'
                plot.data_labels.number_format_is_linked = False
                ch.category_axis.tick_labels.font.size = Pt(11)
                ch.value_axis.tick_labels.font.size = Pt(10)
        pied = f"{n} / {len(liste)}   ·   {d['orateur']}   ·   {mmss(d['debut'])} → {mmss(d['fin'])}"
        texte(s, 0.5, 6.95, 12.3, 0.4, [pied], 11, False, RGBColor(0x66, 0x66, 0x66), False)
        s.notes_slide.notes_text_frame.text = f"[{d['orateur']} — {d['duree']} s]\n{d['note']}"
    sortie = PRES / "presentation.pptx"
    prs.save(sortie)
    print(f"PPTX : {sortie} — {len(liste)} diapositives, {mmss(liste[-1]['fin'])} au total")


# ------------------------------------------------------------------ PDF (hôte, Edge)
CSS = """
@page { size: 338.67mm 190.5mm; margin: 0; }
body { margin: 0; font-family: "Segoe UI", Arial, sans-serif; color: #111; }
.d { width: 338.67mm; height: 190.5mm; position: relative; box-sizing: border-box; padding: 9mm 13mm; break-after: page; overflow: hidden; }
.d h2 { color: #14325c; font-size: 30pt; margin: 0 0 3mm; } .d .barre { width: 40mm; height: 1.8mm; background: #14325c; margin-bottom: 7mm; }
.d ul { font-size: 18pt; line-height: 1.35; padding-left: 8mm; margin: 0; } .d li { margin-bottom: 3mm; }
.d .g { display: flex; gap: 8mm; } .d .g > div { flex: 1; } .d .g img { width: 100%; max-height: 120mm; object-fit: contain; }
.d table { border-collapse: collapse; font-size: 15pt; margin-bottom: 5mm; } .d td { border: 1px solid #b8c2cc; padding: 1.5mm 3mm; }
.d table.entete tr:first-child td { font-weight: 600; background: #e8eef6; } .d .cols { display: flex; gap: 6mm; } .d .cols h3 { color: #14325c; font-size: 19pt; margin: 0 0 3mm; }
.d .cols ul { font-size: 16pt; } .d pre { background: #0f172a; color: #e2e8f0; padding: 4mm; font-size: 14pt; border-radius: 2mm; }
.d .pied { position: absolute; bottom: 5mm; left: 13mm; right: 13mm; font-size: 10pt; color: #666; }
.titre { background: linear-gradient(#14325c 0 56%, #fff 56% 100%); }
.titre h1 { color: #fff; font-size: 54pt; margin: 22mm 0 3mm; } .titre .st { color: #dbe7f7; font-size: 26pt; }
.titre ul { list-style: none; padding: 0; position: absolute; top: 116mm; left: 13mm; right: 13mm; margin: 0; font-size: 17pt; color: #333; }
"""
GRAPHIQUES_SVG = {"panne": "panne_ecriture.svg", "ordre": "ordres.svg", "index": "index_cassandra.svg"}


def html_diapos():
    import html as h
    liste = diapos()
    parties = []
    for n, d in enumerate(liste, 1):
        pied = f'<div class="pied">{n} / {len(liste)} · {h.escape(d["orateur"])} · {mmss(d["debut"])} → {mmss(d["fin"])}</div>'
        if d.get("type") == "titre":
            parties.append(f'<section class="d titre"><h1>{h.escape(d["titre"])}</h1><div class="st">{h.escape(d["sous_titre"])}</div>'
                           f'<ul>{"".join(f"<li>{h.escape(p)}</li>" for p in d["puces"])}</ul>{pied}</section>')
            continue
        corps = ""
        if d.get("tableau"):
            corps += f'<table class="{"entete" if d.get("entete") else ""}">' + "".join("<tr>" + "".join(f"<td>{h.escape(c)}</td>" for c in r) + "</tr>" for r in d["tableau"]) + "</table>"
        if d.get("colonnes"):
            corps += '<div class="cols">' + "".join(f'<div><h3>{h.escape(t)}</h3><ul>{"".join(f"<li>{h.escape(i)}</li>" for i in it)}</ul></div>'
                                                  for t, it in d["colonnes"]) + "</div>"
        puces = f'<ul>{"".join(f"<li>{h.escape(p)}</li>" for p in d.get("puces", []))}</ul>' if d.get("puces") else ""
        droite = ""
        if d.get("image"):
            droite = f'<img src="../../modele/{d["image"].replace(".png", ".svg")}">'
        elif d.get("graphique"):
            droite = f'<img src="../../rapport/figures/{GRAPHIQUES_SVG[d["graphique"]]}">'
        elif d.get("code"):
            droite = f"<pre>{h.escape(d['code'])}</pre>"
        corps += f'<div class="g"><div>{puces}</div><div>{droite}</div></div>' if droite else puces
        parties.append(f'<section class="d"><h2>{h.escape(d["titre"])}</h2><div class="barre"></div>{corps}{pied}</section>')
    page = f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{"".join(parties)}</body></html>'
    (ICI / "presentation.html").write_text(page, encoding="utf-8")
    return len(liste)


def pdf():
    n = html_diapos()
    t = construire.TRAVAIL
    shutil.rmtree(t / "docs", ignore_errors=True)
    shutil.copytree(DOCS, t / "docs", ignore=shutil.ignore_patterns("*.pdf", "*.pptx", "resultats"))
    win = subprocess.run(["wslpath", "-w", str(t)], capture_output=True, text=True, check=True).stdout.strip()
    (t / "presentation.pdf").unlink(missing_ok=True)
    subprocess.run([construire.EDGE, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--print-to-pdf-no-header",
                    f"--print-to-pdf={win}\\presentation.pdf", f"{win}\\docs\\presentation\\source\\presentation.html"],
                   capture_output=True, timeout=300, cwd=t)
    shutil.copy(t / "presentation.pdf", PRES / "presentation.pdf")
    pages = re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(PRES / "presentation.pdf")], capture_output=True,
                                                         text=True).stdout).group(1)
    print(f"PDF : {PRES / 'presentation.pdf'} — {pages} pages pour {n} diapositives")


# ------------------------------------------------------------------ notes orales
DEMO = """## Démonstration en direct (5 minutes)

Préparation, avant la soutenance : `docker compose up -d`, attendre que `docker compose ps` montre `app` « Up ».
Ouvrir deux fenêtres : un terminal dans le dépôt et le navigateur sur http://localhost:8000.

| Minute | Qui | Commande ou action | Ce qu'on montre |
|---|---|---|---|
| 0:00 | Orateur 2 | `docker compose ps` puis `docker compose exec cassandra1 nodetool status colisexpress` | 3 nœuds `UN`, Neo4j, app |
| 0:40 | Orateur 1 | navigateur : http://localhost:8000, saisir `CX-0000001` | suivi public sans connexion (F3) |
| 1:10 | Orateur 1 | `docker compose exec app python -m src.cli q1 CX-0000001` | ordre de réception contre ordre de Lamport |
| 1:50 | Orateur 1 | `docker compose exec app python -m src.cli q2 AG-013 2026-10-01` puis `q3 AG-039 AG-008` | une partition lue ; Dijkstra dans Neo4j |
| 2:40 | Orateur 2 | `docker compose exec app python -m src.cli q4` puis `q5 2026-10-20` | colis en souffrance ; hubs saturés |
| 3:20 | Orateur 2 | `docker compose kill cassandra3` puis `docker compose exec app python -m src.cli q1 CX-0000001` | la lecture fonctionne avec un nœud en moins |
| 4:00 | Orateur 3 | `docker compose start cassandra3` puis `docker compose exec app python -m pytest -k course -q` | course sans LWT (xfail) et avec LWT (vert) |
| 4:20 | Orateur 3 | `docker compose exec app python -m src.cli couper AG-035 AG-015 --simulation` (≈ 40 s) | réacheminement des colis en route (trinôme) |

En cas de problème : `./scripts/demo.sh` rejoue toute la démonstration en moins de 5 minutes.
"""

QUESTIONS = """## Questions probables du jury (réparties entre les trois membres)

| N° | Question | Qui répond | Réponse courte |
|---|---|---|---|
| 1 | Pourquoi Cassandra plutôt que MongoDB pour les événements ? | Orateur 1 | Écriture massive en ajout seul, lecture par clé connue, pair-à-pair sans primaire : la panne d'un nœud n'arrête pas les écritures. MongoDB aurait un primaire par jeu de répliques. |
| 2 | Pourquoi le jour dans la clé de partition de `evenements_par_agence_jour` ? | Orateur 1 | Pour borner la partition : sans lui, un hub accumulerait tous ses événements dans une seule partition. Avec lui, une partition fait environ {{part_agence_moy}} lignes. |
| 3 | Que se passe-t-il si on lit en ONE juste après une écriture en ONE ? | Orateur 2 | R + W = 2 ≤ N = 3 : on peut lire une copie pas encore à jour. C'est la cohérence à terme ; acceptable pour le suivi public. Pour une garantie, QUORUM/QUORUM (4 > 3). |
| 4 | À quoi sert `nodetool repair` si les hints existent ? | Orateur 2 | Les hints ne couvrent qu'une fenêtre limitée (3 h par défaut) et peuvent se perdre ; repair compare les copies (arbres de Merkle) et resynchronise tout. |
| 5 | Pourquoi Lamport ne se trompe-t-il jamais ? | Orateur 3 | Le colis porte la dernière valeur sur son étiquette ; chaque scan prend max(local, étiquette) + 1, donc strictement plus que le scan précédent du même colis. |
| 6 | Lamport donne-t-il l'heure réelle ? | Orateur 3 | Non : un ordre causal, pas une heure. Deux scans de colis différents peuvent avoir le même compteur ; on départage par terminal. |
| 7 | Qu'est-ce qu'une LWT et combien coûte-t-elle ? | Orateur 3 | Une mise à jour conditionnelle exécutée par consensus Paxos : plusieurs allers-retours entre les nœuds, donc plus lente qu'une écriture simple. Réservée à l'étiquette de Lamport. |
| 8 | Comment est calculée la centralité sans GDS ? | Orateur 2 | `apoc.algo.dijkstra` sur toutes les paires d'agences (1 225 chemins) ; on compte les passages par chaque agence intermédiaire. |
| 9 | Comment garantissez-vous la reproductibilité du générateur ? | Orateur 1 | Le hasard du colis i vient de Random(f"{graine}-{i}") ; les timeuuid sont construits avec ce hasard ; une tranche rejouée réécrit les mêmes clés. |
| 10 | Quelle est la plus grande limite du projet ? | Orateur 1 | Les trois nœuds tournent sur un seul ordinateur : l'expérience montre la logique de la réplication, pas les performances réelles d'un cluster. |
| 11 | Comment le réacheminement trouve-t-il les colis concernés sans tout relire ? | Orateur 3 | Il lit les 50 partitions de `colis_non_livres` (colis en route), calcule l'itinéraire une fois par couple (agence courante, destination) et ne recalcule que les couples qui passaient par la liaison coupée. |
| 12 | Pourquoi changer le type de la relation plutôt que la supprimer ? | Orateur 3 | La liaison garde sa durée et sa distance pour être rétablie à l'identique ; Dijkstra ne suit que `LIAISON`, donc aucune autre requête n'est modifiée. |
"""


def notes():
    liste = diapos()
    v = construire.valeurs()
    mots = sum(len(d["note"].split()) for d in liste)
    lignes = ["# Notes orales — soutenance ColisExpress (P11)", "",
              "Format de la plateforme : **10 min d'exposé**, 5 min de démonstration en direct, 10 min de questions individuelles.",
              f"Texte de l'exposé : {mots} mots, soit environ {mots / 130:.1f} min à 130 mots par minute. "
              "Partage (trinôme) : orateur 1 = diapositives 1 à 5 ; orateur 2 = diapositives 6 à 10 ; "
              "orateur 3 = diapositives 11 à 15.", "",
              "## Exposé (10 minutes)", ""]
    for n, d in enumerate(liste, 1):
        lignes += [f"### {n}. {d['titre']} — {d['orateur']} — {mmss(d['debut'])} → {mmss(d['fin'])} ({d['duree']} s)", "", d["note"], ""]
    lignes += [DEMO, resoudre(QUESTIONS, v)]
    (PRES / "notes_orales.md").write_text("\n".join(lignes), encoding="utf-8")
    print(f"Notes : {PRES / 'notes_orales.md'} — {mots} mots ({mots / 130:.1f} min)")


if __name__ == "__main__":
    {"png": png, "pptx": pptx, "pdf": pdf, "notes": notes}[sys.argv[1]]()

#!/usr/bin/env python3
"""Construit docs/rapport/rapport.pdf à partir des sources HTML et des résultats mesurés.

1. lit les sorties brutes de docs/rapport/resultats/ (générateur, analyses, panne, index, tests, démonstration) ;
2. dessine les graphiques en SVG (docs/rapport/figures/) ;
3. remplace chaque jeton {{…}} des parties par une valeur MESURÉE (une valeur absente reste visible : [À MESURER]) ;
4. imprime le PDF avec Microsoft Edge en mode headless (Windows, depuis WSL), en deux passes pour
   numéroter la table des matières ; vérifie le nombre de pages avec pdfinfo.

Usage (sur l'hôte, Python standard uniquement) : python3 docs/rapport/source/construire.py [--sans-pdf]
"""
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
RAPPORT = ICI.parent
RES = RAPPORT / "resultats"
FIG = RAPPORT / "figures"
DOCS = RAPPORT.parent
EDGE = os.environ.get("EDGE", "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
TRAVAIL = Path(os.environ.get("RENDU_WINDOWS", "/mnt/c/Users/Mr Mohamed/ColisExpress_sauvegarde/rendu"))


# ------------------------------------------------------------------ outils
def fr(x, dec=None):
    """Nombre au format français : 500 000 ; 12,5."""
    if x is None:
        return None
    if isinstance(x, float) and dec is None:
        dec = 2 if abs(x) < 100 else 1
    if dec:
        s = f"{x:,.{dec}f}"
    else:
        s = f"{int(round(x)):,}"
    return s.replace(",", " ").replace(".", ",")


def lire_json(nom):
    p = RES / nom
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def lire_csv(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def dernier(motif):
    fichiers = sorted(RES.glob(motif))
    return fichiers[-1] if fichiers else None


def esc(t):
    return html.escape(str(t))


def table(entetes, lignes, num=()):
    h = "<table><tr>" + "".join(f"<th{' class=\"n\"' if i in num else ''}>{esc(e)}</th>" for i, e in enumerate(entetes)) + "</tr>"
    for l in lignes:
        h += "<tr>" + "".join(f"<td{' class=\"n\"' if i in num else ''}>"
                              f"{v if str(v).startswith('<') or '<code>' in str(v) else esc(v)}</td>"
                              for i, v in enumerate(l)) + "</tr>"
    return h + "</table>"


def figure(fichier, legende, n):
    return (f'<figure><img src="../figures/{fichier}" alt="{esc(legende)}">'
            f"<figcaption>Figure {n} — {esc(legende)}</figcaption></figure>")


def barres(fichier, titre, categories, series, unite="", maxi=None, largeur=760, hauteur=300):
    """Histogramme groupé en SVG. series : liste de (nom, couleur, [valeurs])."""
    marge_g, marge_b, marge_h = 60, 55, 40
    w, h = largeur - marge_g - 20, hauteur - marge_b - marge_h
    vmax = maxi or max([v for _, _, vs in series for v in vs if v is not None] + [1]) * 1.12
    n, k = len(categories), len(series)
    groupe = w / max(n, 1)
    b = groupe * 0.7 / k
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {largeur} {hauteur}" width="{largeur}" height="{hauteur}" '
           f'font-family="Segoe UI, Arial, sans-serif" font-size="12"><rect width="100%" height="100%" fill="#fff"/>',
           f'<text x="{largeur / 2}" y="22" text-anchor="middle" font-size="15" font-weight="bold" fill="#1f2937">{esc(titre)}</text>']
    for g in range(5):
        y = marge_h + h - h * g / 4
        out.append(f'<line x1="{marge_g}" y1="{y:.1f}" x2="{marge_g + w}" y2="{y:.1f}" stroke="#e5e7eb"/>'
                   f'<text x="{marge_g - 6}" y="{y + 4:.1f}" text-anchor="end" fill="#555">{fr(vmax * g / 4, 0 if vmax > 20 else 1)}</text>')
    for i, c in enumerate(categories):
        x0 = marge_g + i * groupe + groupe * 0.15
        for j, (nom, coul, vs) in enumerate(series):
            v = vs[i] or 0
            bh = h * v / vmax
            x = x0 + j * b
            out.append(f'<rect x="{x:.1f}" y="{marge_h + h - bh:.1f}" width="{b - 2:.1f}" height="{bh:.1f}" fill="{coul}"/>')
            out.append(f'<text x="{x + (b - 2) / 2:.1f}" y="{marge_h + h - bh - 4:.1f}" text-anchor="middle" font-size="10" fill="#111">'
                       f'{fr(v, 1 if isinstance(v, float) and v < 100 else 0)}</text>')
        out.append(f'<text x="{x0 + groupe * 0.35:.1f}" y="{marge_h + h + 16}" text-anchor="middle" fill="#111">{esc(c)}</text>')
    lx = marge_g
    for nom, coul, _ in series:
        out.append(f'<rect x="{lx}" y="{hauteur - 18}" width="12" height="12" fill="{coul}"/>'
                   f'<text x="{lx + 16}" y="{hauteur - 8}" fill="#111">{esc(nom)}</text>')
        lx += 30 + 9 * len(nom)
    if unite:
        out.append(f'<text x="14" y="{marge_h + h / 2}" transform="rotate(-90 14 {marge_h + h / 2})" text-anchor="middle" fill="#555">{esc(unite)}</text>')
    out.append("</svg>")
    FIG.mkdir(parents=True, exist_ok=True)
    (FIG / fichier).write_text("\n".join(out), encoding="utf-8")


def md_vers_html(texte):
    """Tableaux et titres Markdown simples -> HTML (pour l'annexe de conformité)."""
    sortie, lignes = [], texte.splitlines()
    i = 0
    while i < len(lignes):
        l = lignes[i]
        if l.startswith("|") and i + 1 < len(lignes) and re.match(r"^\|[-| :]+\|$", lignes[i + 1].strip()):
            entetes = [c.strip() for c in l.strip("|").split("|")]
            corps = []
            i += 2
            while i < len(lignes) and lignes[i].startswith("|"):
                corps.append([c.strip() for c in lignes[i].strip("|").split("|")])
                i += 1
            sortie.append(table(entetes, [[re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(c)) if "`" in c else c for c in r]
                                          for r in corps]))
            continue
        if l.startswith("#"):
            sortie.append(f"<h3>{esc(l.lstrip('#').strip())}</h3>")
        elif l.strip():
            sortie.append(f"<p>{esc(l)}</p>")
        i += 1
    return "\n".join(sortie)


def section_demo(texte, debut):
    """Extrait d'une sortie de demo.sh : du titre « ==== debut » au titre suivant."""
    texte = re.sub(r"\x1b\[[0-9;]*m", "", texte)
    m = re.search(r"==== " + re.escape(debut) + r".*?\n(.*?)(?=\n==== |\Z)", texte, re.S)
    return m.group(1).strip() if m else None


# ------------------------------------------------------------------ valeurs mesurées
def valeurs():
    v, n_fig = {}, [3]

    def nf():
        n_fig[0] += 1
        return n_fig[0]

    gen = lire_json("generation_colisexpress_500000.json")
    if gen:
        d = gen["duree_generation_s"]
        v.update(gen_colis=fr(gen["colis"]), gen_evenements=fr(gen["evenements"]),
                 gen_evt_par_colis=fr(gen["evenements_par_colis"], 2),
                 gen_duree=f"{int(d // 3600)} h {int(d % 3600 // 60):02d} min", gen_vitesse=fr(gen["colis_par_seconde"], 1),
                 gen_term_def=str(gen["terminaux_defaillants"]), gen_retards=fr(gen["scans_recus_en_retard"]),
                 gen_retards_pct=fr(100 * gen["scans_recus_en_retard"] / gen["evenements"], 1),
                 gen_bloques=fr(gen["colis_bloques"]), gen_non_livres=fr(gen["colis_non_livres_a_la_reference"]),
                 part_agence_moy="≈ " + fr(gen["evenements"] / (50 * 40)))
        v["TABLE_TYPES"] = table(["Type d'événement", "Nombre"],
                                 [[t, fr(n)] for t, n in gen["evenements_par_type"].items()], num=(1,))

    an = lire_json("analyses.json")
    if an:
        o = an["ordre"]["resultat"]
        v.update(ordre_colis=fr(o["colis"]), ordre_evenements=fr(o["evenements"]),
                 ordre_terminal_pct=fr(o["taux_colis_mal_ordonnes_pct"]["terminal"], 2),
                 ordre_timeuuid_pct=fr(o["taux_colis_mal_ordonnes_pct"]["timeuuid"], 2),
                 ordre_lamport_pct=fr(o["taux_colis_mal_ordonnes_pct"]["lamport"], 0),
                 ordre_duree=fr(an["ordre"]["duree_s"], 0))
        noms = {"terminal": "Horodatage du terminal", "timeuuid": "timeuuid de réception", "lamport": "Horloge de Lamport"}
        v["TABLE_ORDRE"] = table(["Ordre utilisé", "Colis mal ordonnés", "Taux (%)", "Paires inversées", "Taux de paires (%)"],
                                 [[noms[m], fr(o["colis_mal_ordonnes"][m]), fr(o["taux_colis_mal_ordonnes_pct"][m], 2),
                                   fr(o["paires_inversees"][m]), fr(o["taux_paires_inversees_pct"][m], 3)] for m in noms],
                                 num=(1, 2, 3, 4))
        barres("ordres.svg", f"Colis dont l'historique serait mal ordonné ({fr(o['colis'])} colis)",
               [noms[m] for m in noms], [("% des colis", "#2563eb", [o["taux_colis_mal_ordonnes_pct"][m] for m in noms])],
               unite="% des colis", largeur=640, hauteur=280)
        v["FIG_ORDRE"] = figure("ordres.svg", "Erreurs d'ordre selon la méthode (mesure sur le jeu chargé)", nf())
        ex = o.get("exemples") or []
        v["EXEMPLES_ORDRE"] = "<br>".join(
            f"<code>{esc(e['numero'])}</code> : réel {e['reel']}, terminal {e['terminal']}, timeuuid {e['timeuuid']}, Lamport {e['lamport']}"
            for e in ex[:3]) or "—"
        a2 = an["a2"]["resultat"]
        v.update(a2_taux_livres=fr(a2["taux_livres_en_moins_de_48h"], 2), a2_taux_global=fr(a2["taux_global_moins_de_48h"], 2),
                 a2_livres=fr(a2["livres"]), a2_colis=fr(a2["colis"]), a2_eligibles=fr(a2["colis_deposes_avant_reference_moins_48h"]),
                 a2_duree=fr(an["a2"]["duree_s"], 1))
        v["TABLE_STATUTS"] = table(["Statut courant", "Colis"], [[k, fr(x)] for k, x in sorted(a2["par_statut"].items(), key=lambda t: -t[1])], num=(1,))
        a3 = an["a3"]["resultat"]
        v["TABLE_A3"] = table(["Rang", "Agence", "Région", "Hub", "Intermédiarité", "Degré", "Proximité (h)"],
                              [[i + 1, x["code"], x["region"], "oui" if x["hub"] else "non", fr(x["intermediarite"]), x["degre"],
                                fr(x["proximite_h"], 2)] for i, x in enumerate(a3[:10])], num=(0, 4, 5, 6))
        barres("centralite.svg", "Intermédiarité pondérée : 10 agences les plus centrales", [x["code"] for x in a3[:10]],
               [("plus courts chemins traversant l'agence", "#db2777", [x["intermediarite"] for x in a3[:10]])],
               unite="chemins", largeur=760, hauteur=280)
        v["FIG_A3"] = figure("centralite.svg", "Agences les plus centrales (A3, Cypher + APOC)", nf())
        v["a3_duree"] = fr(an["a3"]["duree_s"], 1)
        v["a3_top"] = f"{a3[0]['code']} ({a3[0]['region']})"
        a1 = an["a1"]["resultat"]
        v["a1_colis"] = fr(a1["colis_examines"])
        v["a1_duree"] = fr(an["a1"]["duree_s"], 0)
        v["TABLE_A1"] = table(["Liaison", "Passages", "Moyenne (h)", "Médiane (h)", "Durée du réseau (h, simulée)"],
                              [[x["liaison"], fr(x["passages"]), fr(x["moyenne_h"], 2), fr(x["mediane_h"], 2),
                                fr(x["duree_reseau_h"], 1) if x["duree_reseau_h"] is not None else "—"] for x in a1["liaisons"][:10]],
                              num=(1, 2, 3, 4))
        a4 = an["a4"]["resultat"]
        v["TABLE_A4"] = table(["Hub", "Région", "Transit total", "Transit moyen / jour", "Jours saturés"],
                              [[x["code"], x["region"], fr(x["transit_total"]), fr(x["transit_moyen_par_jour"], 1), x["jours_satures"]]
                               for x in a4["hubs"]], num=(2, 3, 4))
        v["a4_jours"] = str(a4["jours"])
        q5 = an["q5"]["resultat"]
        v["q5_jour"] = q5["jour"]
        v["q5_moyenne"] = fr(q5["moyenne"], 1)
        v["TABLE_Q5"] = table(["Hub", "Région", "Scans de transit", "Ratio / moyenne", "Stock non livré", "Saturé"],
                              [[x["code"], x["region"], fr(x["transit"]), fr(x["ratio"], 2), fr(x["stock_non_livres"]),
                                "<b>oui</b>" if x["saturee"] else "non"] for x in q5["hubs"]], num=(2, 3, 4))
        q4 = an["q4"]["resultat"]
        v["q4_total"] = fr(q4["total"])
        v["q4_duree"] = fr(an["q4"]["duree_s"], 2)
        v["TABLE_TEMPS"] = table(["Requête", "Durée mesurée (s)"],
                                 [[k.upper(), fr(an[k]["duree_s"], 2)] for k in ("q1", "q2", "q3", "q4", "q5", "q6", "q8", "q9", "a2", "a3", "a4")],
                                 num=(1,))

    statut = RES / "nodetool_status.txt"
    if statut.exists():
        v["NODETOOL_STATUS"] = esc(statut.read_text(encoding="utf-8").strip())

    demo = dernier("demo_*.txt")
    if demo:
        t = demo.read_text(encoding="utf-8")
        q1 = section_demo(t, "Q1")
        if q1:
            v["DEMO_Q1"] = esc(q1)
        v["ANNEXE_DEMO"] = esc(re.sub(r"\x1b\[[0-9;]*m", "", t).strip())

    captures = sorted(FIG.glob("web_*.png"))
    if captures:
        legendes = {"web_suivi.png": "Suivi public d'un colis (page sans connexion)",
                    "web_tableau.png": "Tableau de bord du siège (données réelles du jeu chargé)",
                    "web_itineraire.png": "Itinéraire AG-039 → AG-008 calculé dans Neo4j",
                    "web_colis.png": "Historique d'un colis : ordre de Lamport et scans reçus en retard"}
        cellules = "".join(f'<div><img src="../figures/{c.name}" alt="{esc(legendes.get(c.name, c.stem))}">'
                           f'<span>{chr(97 + i)}) {esc(legendes.get(c.name, c.stem))}</span></div>' for i, c in enumerate(captures))
        v["FIG_WEB"] = (f'<figure class="grille">{cellules}<figcaption>Figure {nf()} — Captures réelles de '
                        "l'application web sur le jeu complet</figcaption></figure>")
    else:
        v["FIG_WEB"] = ""

    essai = dernier("panne_*_resume.csv")
    if essai:
        nom = essai.name[len("panne_"):-len("_resume.csv")]
        lignes = lire_csv(essai)
        v["panne_essai"] = nom
        v["TABLE_PANNE"] = table(["Phase", "Niveau", "Opération", "Total", "Succès", "Taux (%)", "Médiane (ms)", "p95 (ms)", "Erreurs"],
                                 [[l["phase"], l["niveau"], l["operation"], l["total"], l["succes"], fr(float(l["taux_succes_pct"]), 1),
                                   fr(float(l["latence_mediane_ms"]), 1) if l["latence_mediane_ms"] else "—",
                                   fr(float(l["latence_p95_ms"]), 1) if l["latence_p95_ms"] else "—", l["erreurs"]] for l in lignes],
                                 num=(3, 4, 5, 6, 7))
        phases = sorted({l["phase"] for l in lignes})
        for op in ("ecriture", "lecture"):
            serie = []
            for niveau, coul in (("ONE", "#16a34a"), ("QUORUM", "#2563eb"), ("ALL", "#dc2626")):
                serie.append((niveau, coul, [next((float(l["taux_succes_pct"]) for l in lignes
                                                   if l["phase"] == ph and l["niveau"] == niveau and l["operation"] == op), 0.0)
                                             for ph in phases]))
            barres(f"panne_{op}.svg", f"Taux de succès des {'écritures' if op == 'ecriture' else 'lectures'} par phase",
                   [ph.split(". ", 1)[1] for ph in phases], serie, unite="% de succès", maxi=100, largeur=700, hauteur=290)
        v["FIG_PANNE"] = figure("panne_ecriture.svg", "Écritures pendant la panne, par niveau de cohérence", nf()) + \
            figure("panne_lecture.svg", "Lectures pendant la panne, par niveau de cohérence", nf())
        for l in lignes:
            cle = f"p{l['phase'][0]}_{l['niveau']}_{l['operation'][0]}"
            v[f"taux_{cle}"] = fr(float(l["taux_succes_pct"]), 1)
            v[f"lat_{cle}"] = fr(float(l["latence_mediane_ms"]), 1) if l["latence_mediane_ms"] else "—"
        ver = RES / f"panne_{nom}_verification.csv"
        if ver.exists():
            vl = lire_csv(ver)
            v["TABLE_PANNE_VERIF"] = table(["Niveau", "Écritures confirmées", "Relues en ALL après repair", "Perdues"],
                                           [[x["niveau"], x["ecritures_confirmees"], x["lues_en_ALL_apres_repair"], x["perdues"]] for x in vl],
                                           num=(1, 2, 3))
            v["panne_perdues"] = str(sum(int(x["perdues"]) for x in vl))
        ph = {l["evenement"]: float(l["t"]) for l in lire_csv(RES / f"panne_{nom}_phases.csv")}
        if "fin_repair" in ph:
            v["panne_repair_s"] = fr(ph["fin_repair"] - ph["debut_repair"], 0)
        v["panne_t1"] = fr(ph["arret"] - ph["debut"], 0)
        v["panne_t2"] = fr(ph["redemarrage"] - ph["arret"], 0)
        v["panne_t3"] = fr(ph["fin_charge"] - ph["redemarrage"], 0)

    idx = lire_json("index.json")
    if idx:
        lc = idx["cassandra"]
        v["TABLE_INDEX_C"] = table(["Requête", "Résultat", "Durée client (s)", "Coordinateur (ms)", "Lignes", "Événements de trace"],
                                   [[r["requete"], "ok" if r["ok"] else "échec : " + r.get("erreur", ""), fr(r["duree_client_s"], 3),
                                     fr(r.get("duree_coordinateur_ms"), 1) or "—", fr(r.get("lignes")) or "—",
                                     fr(r.get("evenements_trace")) or "—"] for r in lc], num=(2, 3, 4, 5))
        ln = idx["neo4j"]
        v["TABLE_INDEX_N"] = table(["Requête", "Lignes", "db hits", "Opérateurs du plan", "Durée (ms)"],
                                   [[r["requete"], r["lignes"], fr(r["db_hits"]), " → ".join(r["operateurs"]), r["duree_ms"]] for r in ln],
                                   num=(1, 2, 4))
        v["index_agence"] = idx["agence"]
        for i, r in enumerate(lc):
            v[f"idx_c{i}_s"] = fr(r["duree_coordinateur_ms"] / 1000, 3 if r["duree_coordinateur_ms"] < 1000 else 1) if r["ok"] else "échec"
            v[f"idx_c{i}_client"] = fr(r["duree_client_s"], 2)
            v[f"idx_c{i}_ev"] = fr(r.get("evenements_trace")) or "—"
        for i, r in enumerate(ln):
            v[f"idx_n{i}_hits"] = fr(r["db_hits"])
        barres("index_cassandra.svg", "Cassandra : durée côté coordinateur (s, TRACING)", ["sans index", "index SAI", "table dédiée"],
               [("durée coordinateur (s)", "#2563eb", [r["duree_coordinateur_ms"] / 1000 if r["ok"] else 0 for r in lc])], unite="secondes",
               largeur=620, hauteur=260)
        barres("index_neo4j.svg", "Neo4j : db hits (PROFILE)", ["sans index", "avec index"],
               [("db hits", "#db2777", [r["db_hits"] for r in ln])], unite="db hits", largeur=520, hauteur=260)
        v["FIG_INDEX"] = figure("index_cassandra.svg", "Effet de l'index et de la table dédiée (TRACING)", nf()) + \
            figure("index_neo4j.svg", "Effet de l'index sur Agence.code (PROFILE)", nf())

    tests = RES / "tests.txt"
    if tests.exists():
        t = tests.read_text(encoding="utf-8")
        m = re.findall(r"(\d+ passed[^\n=]*)", t)
        v["tests_pytest"] = m[-1].strip() if m else None
        m = re.search(r"Ran (\d+) tests? in ([\d.]+)s\s+OK", t)
        v["tests_django"] = f"{m.group(1)} tests réussis en {m.group(2).replace('.', ',')} s" if m else None

    clone = lire_json("clone.json")
    v.update({k: esc(x) for k, x in clone.items()})

    conf = RES / "conformite.md"
    if conf.exists():
        v["ANNEXE_CONFORMITE"] = md_vers_html(conf.read_text(encoding="utf-8"))
    v["ANNEXE_FICHIERS"] = "<ul>" + "".join(f"<li><code>{esc(p.name)}</code></li>" for p in sorted(RES.iterdir())
                                            if p.is_file()) + "</ul>"
    return {k: x for k, x in v.items() if x is not None}


# ------------------------------------------------------------------ assemblage, table des matières, PDF
def assembler(v, pages=None):
    corps = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ICI / "parties").glob("*.html")))
    n = [0]

    def ajouter_id(m):
        n[0] += 1
        return f'<h2 id="s{n[0]}"{m.group(1)}>'
    corps = re.sub(r"<h2(?! id=)([^>]*)>", ajouter_id, corps)
    titres = re.findall(r'<h([12]) id="([^"]+)"[^>]*>(.*?)</h\1>', corps, re.S)
    lignes = []
    for niveau, ident, texte in titres:
        if ident in ("resume", "tdm", "ia"):
            continue
        propre = re.sub(r"<[^>]+>", "", texte).strip()
        p = (pages or {}).get(ident, "")
        lignes.append(f'<li class="n{niveau}"><span class="t"><a href="#{ident}">{esc(propre)}</a></span><span class="p">{p}</span></li>')
    v = dict(v, TABLE_DES_MATIERES='<ul class="tdm">' + "".join(lignes) + "</ul>")
    manquants = set()

    def remplacer(m):
        cle = m.group(1)
        if cle in v:
            return str(v[cle])
        manquants.add(cle)
        return f'<span class="a-completer">[À MESURER : {cle}]</span>'
    corps = re.sub(r"\{\{(\w+)\}\}", remplacer, corps)
    numero = [0]

    def renumeroter(m):                       # figures numérotées dans l'ordre du document
        numero[0] += 1
        return f"<figcaption>Figure {numero[0]} —"
    corps = re.sub(r"<figcaption>Figure \d+ —", renumeroter, corps)
    page = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>ColisExpress — rapport P11</title>'
            '<link rel="stylesheet" href="style.css"></head><body>' + corps + "</body></html>")
    (ICI / "rapport.html").write_text(page, encoding="utf-8")
    return titres, manquants


def imprimer(pdf):
    if TRAVAIL.exists():
        shutil.rmtree(TRAVAIL / "docs", ignore_errors=True)
    TRAVAIL.mkdir(parents=True, exist_ok=True)
    shutil.copytree(DOCS, TRAVAIL / "docs", ignore=shutil.ignore_patterns("*.pdf", "*.pptx", "resultats"))
    win = subprocess.run(["wslpath", "-w", str(TRAVAIL)], capture_output=True, text=True, check=True).stdout.strip()
    sortie = win + "\\rapport.pdf"
    source = win + "\\docs\\rapport\\source\\rapport.html"
    (TRAVAIL / "rapport.pdf").unlink(missing_ok=True)
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--print-to-pdf-no-header",
                    "--virtual-time-budget=10000", f"--print-to-pdf={sortie}", source],
                   capture_output=True, timeout=300, cwd=TRAVAIL)
    shutil.copy(TRAVAIL / "rapport.pdf", pdf)


def pages_des_titres(pdf, titres):
    nb = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout).group(1))
    textes = [subprocess.run(["pdftotext", "-f", str(i), "-l", str(i), "-layout", str(pdf), "-"],
                             capture_output=True, text=True).stdout for i in range(1, nb + 1)]
    normal = [re.sub(r"\s+", " ", t) for t in textes]
    pages, depart = {}, 3
    for niveau, ident, texte in titres:
        propre = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(texte))).strip()
        cle = propre[:40]
        for i in range(depart, nb + 1):
            if cle in normal[i - 1]:
                pages[ident] = i
                depart = i
                break
    return pages, nb


def main():
    v = valeurs()
    titres, manquants = assembler(v)
    print(f"{len(v)} valeurs mesurées injectées ; jetons sans mesure : {sorted(manquants) or 'aucun'}")
    if "--sans-pdf" in sys.argv:
        return
    pdf = RAPPORT / "rapport.pdf"
    imprimer(pdf)
    pages, nb = pages_des_titres(pdf, titres)
    assembler(v, pages)                       # seconde passe : numéros de page dans la table des matières
    imprimer(pdf)
    _, nb2 = pages_des_titres(pdf, titres)
    annexes = pages.get("annexes", nb2 + 1)
    print(f"PDF : {pdf} — {nb2} pages au total, {annexes - 1} pages avant les annexes")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Construit docs/rapport/rapport.docx (version Word modifiable du rapport) à partir de rapport.html.

Mise en forme : Times New Roman 12 pt, interligne 1,5, texte justifié, marges de 2,5 cm, A4 ;
titres en noir ; tableaux sans couleur (bordures noires fines, en-tête en gras) ; table des matières
automatique (champ Word : clic droit > Mettre à jour les champs) ; numéros de page en bas.
Les figures SVG sont d'abord converties en PNG (docs/rapport/word/figures/, par rendre_figures.py).

Usage (dans le conteneur python:3.12-slim avec python-docx) :
    python docs/rapport/source/construire_word.py
"""
import re
import sys
from pathlib import Path

import lxml.html
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

ICI = Path(__file__).resolve().parent
RAPPORT = ICI.parent
SOURCE = ICI / "rapport.html"
SORTIE = RAPPORT / "rapport.docx"
PNG = RAPPORT / "word" / "figures"

POLICE = "Times New Roman"
CODE = "Courier New"
NOIR = RGBColor(0, 0, 0)
LARGEUR_TEXTE = Cm(16)  # A4 (21 cm) moins 2 x 2,5 cm


# ------------------------------------------------------------------ styles
def fixer_police(style_ou_run, nom, taille=None, gras=None, italique=None):
    f = style_ou_run.font
    f.name = nom
    if taille:
        f.size = Pt(taille)
    if gras is not None:
        f.bold = gras
    if italique is not None:
        f.italic = italique
    f.color.rgb = NOIR
    rpr = style_ou_run.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for att in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(att), nom)
    for att in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        if rfonts.get(qn(att)) is not None:
            del rfonts.attrib[qn(att)]


def preparer_styles(doc):
    st = doc.styles
    normal = st["Normal"]
    fixer_police(normal, POLICE, 12)
    langue = OxmlElement("w:lang")  # correcteur orthographique en français
    langue.set(qn("w:val"), "fr-FR")
    normal.element.get_or_add_rPr().append(langue)
    pf = normal.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_before = Pt(0)
    pf.space_after = Pt(6)
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for niveau, taille, avant, apres in ((1, 16, 0, 12), (2, 14, 12, 6), (3, 12, 10, 4)):
        h = st[f"Heading {niveau}"]
        fixer_police(h, POLICE, taille, gras=True, italique=(niveau == 3))
        h.paragraph_format.space_before = Pt(avant)
        h.paragraph_format.space_after = Pt(apres)
        h.paragraph_format.keep_with_next = True
        h.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        h.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for nom in ("Title", "Subtitle", "Caption"):
        if nom in [s.name for s in st]:
            fixer_police(st[nom], POLICE)
    # styles de la table des matières : Times, sans couleur
    for k in (1, 2, 3):
        try:
            s = st[f"TOC {k}"]
        except KeyError:
            s = st.add_style(f"TOC {k}", 1)
            s.base_style = normal
            # nom interne de Word (« toc 1 ») et pas de style personnalisé : Word le reconnaît
            # comme son style de table des matières et l'applique à la mise à jour du champ
            s.element.find(qn("w:name")).set(qn("w:val"), f"toc {k}")
            if s.element.get(qn("w:customStyle")) is not None:
                del s.element.attrib[qn("w:customStyle")]
        fixer_police(s, POLICE, 12 if k == 1 else 11, gras=(k == 1))
        s.paragraph_format.left_indent = Cm(0.6 * (k - 1))
        s.paragraph_format.space_after = Pt(2)
        s.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE


# ------------------------------------------------------------------ outils XML
def champ(paragraphe, instruction, texte_provisoire=""):
    """Insère un champ Word (PAGE, TOC…) dans le paragraphe."""
    def r(enfant):
        run = paragraphe.add_run()
        run._r.append(enfant)
        return run
    debut = OxmlElement("w:fldChar")
    debut.set(qn("w:fldCharType"), "begin")
    debut.set(qn("w:dirty"), "true")
    r(debut)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    r(instr)
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    r(sep)
    paragraphe.add_run(texte_provisoire)
    fin = OxmlElement("w:fldChar")
    fin.set(qn("w:fldCharType"), "end")
    r(fin)


def bordures_tableau(table):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for cote in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{cote}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "000000")
        b.append(e)
    tblPr.append(b)


def marges_cellules(table, haut=40, cote=80):
    tblPr = table._tbl.tblPr
    m = OxmlElement("w:tblCellMar")
    for nom, v in (("top", haut), ("bottom", haut), ("left", cote), ("right", cote)):
        e = OxmlElement(f"w:{nom}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        m.append(e)
    tblPr.append(m)


def repeter_entete(ligne):
    trPr = ligne._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader")
    e.set(qn("w:val"), "true")
    trPr.append(e)


def bordure_paragraphe(p):
    pPr = p._p.get_or_add_pPr()
    b = OxmlElement("w:pBdr")
    for cote in ("top", "left", "bottom", "right"):
        e = OxmlElement(f"w:{cote}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "4")
        e.set(qn("w:color"), "000000")
        b.append(e)
    pPr.append(b)


# ------------------------------------------------------------------ texte en ligne
def texte_propre(t):
    return re.sub(r"\s+", " ", t or "")


def ajouter_en_ligne(p, el, gras=False, italique=False, code=False, taille=None, exposant=False):
    """Ajoute au paragraphe le texte de l'élément et de ses enfants, avec la mise en forme."""
    def run(texte, g, i, c, e):
        if not texte:
            return
        r = p.add_run(texte)
        r.bold = g or None
        r.italic = i or None
        if c:
            fixer_police(r, CODE, (taille or 12) - 1.5)
        elif taille:
            r.font.size = Pt(taille)
        if e:
            r.font.superscript = True

    run(texte_propre(el.text), gras, italique, code, exposant)
    for enfant in el:
        tag = enfant.tag if isinstance(enfant.tag, str) else ""
        if tag == "br":
            p.add_run().add_break()
        else:
            ajouter_en_ligne(p, enfant,
                             gras=gras or tag in ("b", "strong", "th") or "a-completer" in (enfant.get("class") or ""),
                             italique=italique or tag in ("i", "em") or "simule" in (enfant.get("class") or ""),
                             code=code or tag == "code", taille=taille, exposant=exposant or tag == "sup")
        run(texte_propre(enfant.tail), gras, italique, code, exposant)


def nettoyer_bords(p):
    """Supprime l'espace en début et en fin de paragraphe."""
    if p.runs:
        p.runs[0].text = p.runs[0].text.lstrip()
        p.runs[-1].text = p.runs[-1].text.rstrip()


# ------------------------------------------------------------------ blocs
class Rapport:
    def __init__(self):
        self.doc = Document()
        preparer_styles(self.doc)
        s = self.doc.sections[0]
        s.page_height, s.page_width = Cm(29.7), Cm(21)
        s.top_margin = s.bottom_margin = s.left_margin = s.right_margin = Cm(2.5)
        self.premier_h1 = True
        self.figures = 0

    def paragraphe(self, el, style=None):
        p = self.doc.add_paragraph(style=style)
        ajouter_en_ligne(p, el)
        nettoyer_bords(p)
        if not p.text.strip():
            p._p.getparent().remove(p._p)
            return None
        return p

    def titre(self, el, niveau):
        texte = texte_propre(el.text_content()).strip()
        # Saut de page seulement avant la partie 1 et avant les annexes : les autres parties
        # s'enchaînent (24 pt d'espace), ce qui garde le rapport dans la limite de 35 pages.
        saut = niveau == 1 and not self.premier_h1 and (re.match(r"^1\.\s", texte) or texte.startswith("Annexe"))
        self.premier_h1 = False
        h = self.doc.add_heading(level=niveau)
        if saut:
            h.paragraph_format.page_break_before = True
        elif niveau == 1:
            h.paragraph_format.space_before = Pt(24)
        ajouter_en_ligne(h, el)
        nettoyer_bords(h)
        for r in h.runs:
            r.font.color.rgb = NOIR
            r.font.name = POLICE

    def liste(self, el, ordonnee, niveau=0):
        k = 0
        for li in el:
            if not isinstance(li.tag, str) or li.tag != "li":
                continue
            k += 1
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Cm(0.9 + 0.7 * niveau)
            pf.first_line_indent = Cm(-0.6)
            pf.space_after = Pt(3)
            pf.tab_stops.add_tab_stop(Cm(0.9 + 0.7 * niveau))
            p.add_run((f"{k}." if ordonnee else ("–" if niveau else "•")) + "\t")
            # texte de l'élément, sans les sous-listes
            sous = [c for c in li if isinstance(c.tag, str) and c.tag in ("ul", "ol")]
            for c in sous:
                li.remove(c)
            ajouter_en_ligne(p, li)
            nettoyer_bords(p)
            for c in sous:
                self.liste(c, c.tag == "ol", niveau + 1)

    def tableau(self, el):
        lignes = [tr for tr in el.iter("tr")]
        if not lignes:
            return
        ncol = max(sum(int(c.get("colspan", 1)) for c in tr if isinstance(c.tag, str) and c.tag in ("td", "th"))
                   for tr in lignes)
        # largeurs proportionnelles à la longueur du contenu (bornées)
        poids = [0.0] * ncol
        for tr in lignes:
            j = 0
            for c in tr:
                if not isinstance(c.tag, str) or c.tag not in ("td", "th"):
                    continue
                if j < ncol:
                    poids[j] = max(poids[j], min(len(texte_propre(c.text_content())), 60))
                j += int(c.get("colspan", 1))
        poids = [max(w, 6) for w in poids]
        total = sum(poids)
        largeurs = [LARGEUR_TEXTE * w / total for w in poids]
        t = self.doc.add_table(rows=len(lignes), cols=ncol)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        bordures_tableau(t)
        marges_cellules(t)
        for i, tr in enumerate(lignes):
            cellules = [c for c in tr if isinstance(c.tag, str) and c.tag in ("td", "th")]
            j = 0
            entete = all(c.tag == "th" for c in cellules)
            for c in cellules:
                if j >= ncol:
                    break
                cell = t.cell(i, j)
                span = int(c.get("colspan", 1))
                if span > 1 and j + span - 1 < ncol:
                    cell = cell.merge(t.cell(i, j + span - 1))
                p = cell.paragraphs[0]
                p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
                p.paragraph_format.space_after = Pt(0)
                numerique = "n" in (c.get("class") or "").split()
                p.paragraph_format.alignment = (WD_ALIGN_PARAGRAPH.RIGHT if numerique and c.tag != "th"
                                                else WD_ALIGN_PARAGRAPH.LEFT)
                ajouter_en_ligne(p, c, gras=(c.tag == "th"), taille=10)
                nettoyer_bords(p)
                for r in p.runs:
                    if r.font.name != CODE:
                        r.font.size = Pt(10)
                j += span
            if entete and i == 0:
                repeter_entete(t.rows[0])
        for i, row in enumerate(t.rows):
            for j, cell in enumerate(row.cells):
                cell.width = largeurs[min(j, ncol - 1)]
        apres = self.doc.add_paragraph()
        apres.paragraph_format.space_after = Pt(0)
        apres.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE

    def grille(self, el):
        """Planche de captures (figure.grille) : tableau 2 colonnes sans bordure, image + sous-légende."""
        cases = [d for d in el if isinstance(d.tag, str) and d.tag == "div"]
        t = self.doc.add_table(rows=(len(cases) + 1) // 2, cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        for k, case in enumerate(cases):
            cell = t.cell(k // 2, k % 2)
            cell.width = Cm(8)
            img = case.find(".//img")
            png = PNG / (Path(img.get("src")).stem + ".png")
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p.paragraph_format.space_after = Pt(2)
            if png.exists():
                p.add_run().add_picture(str(png), width=Cm(7.6))
            span = case.find(".//span")
            if span is not None:
                q = cell.add_paragraph()
                q.alignment = WD_ALIGN_PARAGRAPH.CENTER
                q.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
                q.paragraph_format.space_after = Pt(6)
                ajouter_en_ligne(q, span, taille=9)
                nettoyer_bords(q)
        legende = el.find(".//figcaption")
        if legende is not None:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p.paragraph_format.space_after = Pt(10)
            ajouter_en_ligne(p, legende, italique=True, taille=10)
            nettoyer_bords(p)

    def figure(self, el):
        if "grille" in (el.get("class") or ""):
            return self.grille(el)
        img = el.find(".//img")
        legende = el.find(".//figcaption")
        if img is not None:
            src = Path(img.get("src")).name
            png = PNG / (Path(src).stem + ".png")
            if not png.exists():
                print(f"  figure absente : {png}", file=sys.stderr)
            else:
                with Image.open(png) as im:
                    w, h = im.size
                largeur = Cm(15)
                hauteur_max = Cm(11)
                if largeur * h / w > hauteur_max:
                    largeur = int(hauteur_max * w / h)
                p = self.doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.keep_with_next = True
                p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
                p.add_run().add_picture(str(png), width=largeur)
        if legende is not None:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p.paragraph_format.space_after = Pt(10)
            ajouter_en_ligne(p, legende, italique=True, taille=10)
            nettoyer_bords(p)

    def code(self, el):
        texte = el.text_content().rstrip("\n")
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
        pf.left_indent = Cm(0.3)
        pf.space_after = Pt(8)
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        bordure_paragraphe(p)
        lignes = texte.split("\n")
        for k, ligne in enumerate(lignes):
            r = p.add_run(ligne)
            fixer_police(r, CODE, 8.5)
            if k < len(lignes) - 1:
                r.add_break()

    def encadre(self, el):
        for enfant in el:
            if not isinstance(enfant.tag, str):
                continue
            if enfant.tag == "p":
                p = self.paragraphe(enfant)
                if p is not None:
                    bordure_paragraphe(p)
            elif enfant.tag in ("ul", "ol"):
                self.liste(enfant, enfant.tag == "ol")

    def garde(self, el):
        d = self.doc

        def ligne(texte, taille=12, gras=False, apres=6, avant=0):
            p = d.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(avant)
            p.paragraph_format.space_after = Pt(apres)
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            r = p.add_run(texte)
            r.font.size = Pt(taille)
            r.bold = gras
            return p

        etab = el.find_class("etab")[0]
        for morceau in lxml.html.tostring(etab, encoding="unicode").split("<br>"):
            t = texte_propre(lxml.html.fromstring(f"<div>{morceau}</div>").text_content()).strip()
            if t:
                ligne(t, 12, apres=2)
        ligne("ColisExpress", 28, gras=True, avant=110, apres=8)
        sous = el.find_class("sous-titre")[0]
        for morceau in lxml.html.tostring(sous, encoding="unicode").split("<br>"):
            t = texte_propre(lxml.html.fromstring(f"<div>{morceau}</div>").text_content()).strip()
            if t:
                ligne(t, 14, apres=4)
        cadre = el.find_class("cadre")[0]
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(90)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        ajouter_en_ligne(p, cadre)
        nettoyer_bords(p)
        bas = el.find_class("bas")[0]
        q = d.add_paragraph()
        q.alignment = WD_ALIGN_PARAGRAPH.CENTER
        q.paragraph_format.space_before = Pt(60)
        ajouter_en_ligne(q, bas, italique=True, taille=11)
        nettoyer_bords(q)
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def table_des_matieres(self):
        p = self.doc.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        champ(p, 'TOC \\o "1-2" \\h \\z \\u',
              "Clic droit ici > « Mettre à jour les champs » pour afficher la table des matières.")

    # ------------------------------------------------------------------
    def construire(self, html):
        corps = lxml.html.fromstring(html).find(".//body")
        for el in corps:
            if not isinstance(el.tag, str):
                continue
            tag, classe = el.tag, (el.get("class") or "")
            if tag == "section" and "garde" in classe:
                self.garde(el)
            elif tag in ("h1", "h2", "h3"):
                self.titre(el, int(tag[1]))
            elif tag == "ul" and "tdm" in classe:
                self.table_des_matieres()
            elif tag == "p":
                self.paragraphe(el)
            elif tag in ("ul", "ol"):
                self.liste(el, tag == "ol")
            elif tag == "table":
                self.tableau(el)
            elif tag == "figure":
                self.figure(el)
            elif tag == "pre":
                self.code(el)
            elif tag == "div" and "encadre" in classe:
                self.encadre(el)
            elif tag == "div":
                self.paragraphe(el)
            else:
                print(f"  bloc ignoré : <{tag} class='{classe}'>", file=sys.stderr)
        self.pied_de_page()
        reglages = self.doc.settings.element
        maj = OxmlElement("w:updateFields")
        maj.set(qn("w:val"), "true")
        reglages.append(maj)
        lang = OxmlElement("w:themeFontLang")
        lang.set(qn("w:val"), "fr-FR")
        reglages.append(lang)

    def pied_de_page(self):
        s = self.doc.sections[0]
        s.different_first_page_header_footer = True  # pas de numéro sur la page de garde
        p = s.footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        champ(p, "PAGE", "1")
        for r in p.runs:
            r.font.size = Pt(10)


def main():
    html = SOURCE.read_text(encoding="utf-8")
    r = Rapport()
    r.construire(html)
    r.doc.core_properties.title = "ColisExpress — rapport du projet P11"
    r.doc.core_properties.author = "Trinôme ColisExpress"
    r.doc.core_properties.language = "fr-FR"
    r.doc.save(SORTIE)
    print(f"Word : {SORTIE} ({SORTIE.stat().st_size // 1024} Ko)")


if __name__ == "__main__":
    main()

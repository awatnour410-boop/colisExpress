#!/usr/bin/env python3
"""Convertit les figures du rapport en PNG pour la version Word (docs/rapport/word/figures/).

Word n'affiche pas les SVG de façon fiable : chaque SVG est rendu en PNG (résolution x2) par
Microsoft Edge en mode headless, depuis WSL ; les PNG existants sont copiés tels quels.
Usage (sur l'hôte, Python standard) : python3 docs/rapport/source/rendre_figures.py
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

ICI = Path(__file__).resolve().parent
RAPPORT = ICI.parent
SORTIE = RAPPORT / "word" / "figures"
EDGE = os.environ.get("EDGE", "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
TRAVAIL = Path(os.environ.get("RENDU_WINDOWS", "/mnt/c/Users/Mr Mohamed/ColisExpress_sauvegarde/rendu")) / "figures"


def windows(p):
    """Chemin Windows (wslpath exige un dossier existant : on convertit le dossier, puis on ajoute le nom)."""
    p = Path(p)
    dossier = subprocess.run(["wslpath", "-w", str(p.parent)], capture_output=True, text=True, check=True).stdout.strip()
    return dossier + "\\" + p.name


def taille_svg(texte):
    w = re.search(r'<svg[^>]*\swidth="([\d.]+)', texte)
    h = re.search(r'<svg[^>]*\sheight="([\d.]+)', texte)
    if w and h:
        return float(w.group(1)), float(h.group(1))
    vb = re.search(r'viewBox="[\d.\-]+ [\d.\-]+ ([\d.]+) ([\d.]+)"', texte)
    return (float(vb.group(1)), float(vb.group(2))) if vb else (800.0, 500.0)


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    TRAVAIL.mkdir(parents=True, exist_ok=True)
    html = (ICI / "rapport.html").read_text(encoding="utf-8")
    for src in re.findall(r'<img src="([^"]+)"', html):
        chemin = (ICI / src).resolve()
        cible = SORTIE / (chemin.stem + ".png")
        if chemin.suffix.lower() == ".png":
            shutil.copy2(chemin, cible)
            print(f"copié  {cible.name}")
            continue
        texte = chemin.read_text(encoding="utf-8")
        w, h = taille_svg(texte)
        w, h = int(round(w)), int(round(h))
        svg = TRAVAIL / chemin.name
        svg.write_text(texte, encoding="utf-8")
        page = TRAVAIL / (chemin.stem + ".html")
        page.write_text(f'<!doctype html><html><body style="margin:0;background:#fff">'
                        f'<img src="{chemin.name}" style="display:block;width:{w}px;height:{h}px"></body></html>',
                        encoding="utf-8")
        png = TRAVAIL / (chemin.stem + ".png")
        if png.exists():
            png.unlink()
        subprocess.run([EDGE, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        f"--window-size={w},{h}", f"--screenshot={windows(png)}", windows(page)],
                       capture_output=True, timeout=120)
        if png.exists():
            shutil.copy2(png, cible)
            print(f"rendu  {cible.name} ({w}x{h})")
        else:
            print(f"ÉCHEC  {chemin.name}")


if __name__ == "__main__":
    main()

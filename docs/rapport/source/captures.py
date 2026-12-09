#!/usr/bin/env python3
"""Captures PNG des pages rendues par scripts/captures_web.py (Edge headless, sur l'hôte Windows/WSL).
Usage : python3 docs/rapport/source/captures.py  ->  docs/rapport/figures/web_*.png"""
import shutil
import subprocess
from pathlib import Path

import construire

WEB = construire.RES / "web"
TRAVAIL = construire.TRAVAIL / "web"
shutil.rmtree(TRAVAIL, ignore_errors=True)
shutil.copytree(WEB, TRAVAIL)
win = subprocess.run(["wslpath", "-w", str(TRAVAIL)], capture_output=True, text=True, check=True).stdout.strip()
construire.FIG.mkdir(parents=True, exist_ok=True)
for page in sorted(TRAVAIL.glob("web_*.html")):
    png = page.with_suffix(".png").name
    subprocess.run([construire.EDGE, "--headless", "--disable-gpu", "--hide-scrollbars", "--window-size=1280,860",
                    f"--screenshot={win}\\{png}", f"{win}\\{page.name}"], capture_output=True, timeout=120, cwd=TRAVAIL)
    if (TRAVAIL / png).exists():
        shutil.copy(TRAVAIL / png, construire.FIG / png)
        print("capture :", construire.FIG / png)

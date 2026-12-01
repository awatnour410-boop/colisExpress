"""Rendu réel des pages de l'application (données du cluster) pour les captures du rapport,
et test de fumée de toutes les pages. Aucun mot de passe : la session du siège est créée directement.

Usage (conteneur app) : python scripts/captures_web.py
Sorties : docs/rapport/resultats/web/*.html (puis capturées en PNG par Edge sur l'hôte) et web/fumee.txt
"""
import os
import re
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src" / "web"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "colisexpress_project.settings")
import django  # noqa: E402

django.setup()
from django.test import Client  # noqa: E402
from django.test.utils import setup_test_environment  # noqa: E402

SORTIE = RACINE / "docs" / "rapport" / "resultats" / "web"
STATIQUE = RACINE / "src" / "web" / "core" / "static"

PAGES = {
    "web_suivi": ("/?numero=CX-0000001", False),
    "web_tableau": ("/tableau-de-bord/", True),
    "web_colis": ("/colis/CX-0000001/", True),
    "web_itineraire": ("/itineraires/?depart=AG-039&arrivee=AG-008", True),
}
AUTRES = ["/statistiques/", "/colis/", "/colis/?filtre=souffrance", "/colis/?filtre=TRI", "/agences/",
          "/agences/AG-001/", "/reseau/", "/connexion/"]


def main():
    setup_test_environment()
    SORTIE.mkdir(parents=True, exist_ok=True)
    public, siege = Client(), Client()
    s = siege.session
    s["compte"] = {"role": "siege", "code": "", "nom": "Colis Express", "initiales": "CE"}
    s.save()
    agence = Client()
    s = agence.session
    s["compte"] = {"role": "agence", "code": "AG-001", "nom": "Agence Centre 1", "initiales": "001"}
    s.save()
    lignes = []
    for nom, (url, connecte) in PAGES.items():
        t0 = time.time()
        r = (siege if connecte else public).get(url)
        lignes.append(f"{r.status_code}  {time.time() - t0:6.2f} s  siège={connecte}  {url}")
        page = r.content.decode("utf-8")
        page = re.sub(r'(href|src)="/static/', lambda m: f'{m.group(1)}="static/', page)
        (SORTIE / f"{nom}.html").write_text(page, encoding="utf-8")
    for url in AUTRES:
        t0 = time.time()
        r = siege.get(url)
        lignes.append(f"{r.status_code}  {time.time() - t0:6.2f} s  siège=True  {url}")
    for url in ["/tableau-de-bord/", "/statistiques/", "/reseau/"]:      # contrôle d'accès (bug B6)
        r = agence.get(url)
        lignes.append(f"{r.status_code}  agence AG-001 -> {url} redirigée vers {r.get('Location')}")
    r = agence.get("/agence/tableau-de-bord/")
    lignes.append(f"{r.status_code}  agence AG-001 -> son propre tableau de bord")
    (SORTIE / "fumee.txt").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print("\n".join(lignes))
    if (SORTIE / "static").exists():
        import shutil
        shutil.rmtree(SORTIE / "static")
    import shutil
    shutil.copytree(STATIQUE, SORTIE / "static")


if __name__ == "__main__":
    main()

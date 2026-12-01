"""Exécute les traitements analytiques sur le jeu chargé et enregistre les sorties brutes
(docs/rapport/resultats/analyses.json) utilisées par le rapport et la présentation.

Usage (conteneur app) : python scripts/collecter_resultats.py [--echantillon 100000]
Les parcours complets d'evenements_par_colis (≈ 3 M de lignes) sont limités à un échantillon :
les partitions sont lues dans l'ordre des jetons (hachage), donc un échantillon sans biais de numéro.
"""
import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from src import ordre, requetes  # noqa: E402

SORTIE = RACINE / "docs" / "rapport" / "resultats" / "analyses.json"


def chronometre(nom, fonction, *args, **kwargs):
    t0 = time.time()
    r = fonction(*args, **kwargs)
    duree = round(time.time() - t0, 2)
    print(f"  {nom} : {duree} s", flush=True)
    return {"duree_s": duree, "resultat": r}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--echantillon", type=int, default=100000)
    a = p.parse_args()
    ref = requetes.date_reference()
    jour_q5 = (ref - timedelta(days=20)).date()
    res = {"calcule_le": datetime.now().isoformat(timespec="seconds"), "date_reference": ref.isoformat()}
    print("Collecte des analyses")
    res["q1"] = chronometre("Q1", requetes.historique, "CX-0000001")
    res["q2"] = chronometre("Q2", requetes.colis_du_jour, "AG-013", "2026-10-01", "ARRIVEE")
    res["q3"] = chronometre("Q3", requetes.itineraire, "AG-039", "AG-008")
    res["q4"] = chronometre("Q4", requetes.colis_en_souffrance, limite=20)
    res["q5"] = chronometre("Q5", requetes.agences_saturees, jour_q5)
    res["q6"] = chronometre("Q6", requetes.statut, "CX-0000001")
    res["q8"] = chronometre("Q8", requetes.voisines, "AG-001")
    res["q9"] = chronometre("Q9", requetes.activite, "AG-001", jour_q5, 7)
    res["a3"] = chronometre("A3", requetes.centralite)
    res["a4"] = chronometre("A4", requetes.saturation_periode, date(2026, 10, 1), (ref - timedelta(days=1)).date())
    res["a2"] = chronometre("A2", requetes.livraison_48h)
    res["ordre"] = chronometre("ordres", ordre.comparer, max_colis=a.echantillon)
    res["a1"] = chronometre("A1", requetes.delai_par_liaison, max_colis=a.echantillon // 2)
    SORTIE.write_text(json.dumps(res, default=str, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Enregistré : {SORTIE}")


if __name__ == "__main__":
    main()

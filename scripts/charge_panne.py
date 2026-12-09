"""Charge et analyse de l'expérience de panne (E4), pilotée par scripts/panne.sh.

  python scripts/charge_panne.py charger ESSAI DUREE   -> écrit/lit en ONE, QUORUM et ALL en parallèle,
                                                          journal opération par opération (CSV)
  python scripts/charge_panne.py verifier ESSAI        -> relit en ALL chaque écriture confirmée
  python scripts/charge_panne.py analyser ESSAI        -> tableau par niveau et par phase (CSV + Markdown)

Les instants de la panne (arrêt, redémarrage, repair) sont écrits par panne.sh dans
docs/rapport/resultats/panne_<ESSAI>_phases.csv.
"""
import csv
import statistics
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

from cassandra.query import SimpleStatement

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from src import bases  # noqa: E402

DOSSIER = RACINE / "docs" / "rapport" / "resultats"
NIVEAUX = ("ONE", "QUORUM", "ALL")
CADENCE = 0.1            # une écriture + une lecture toutes les 100 ms par niveau


def charger(essai, duree):
    s = bases.cassandra()
    ecr = s.prepare("INSERT INTO essais_panne (essai, niveau, numero, valeur) VALUES (?, ?, ?, ?)")
    lec = s.prepare("SELECT valeur FROM essais_panne WHERE essai = ? AND niveau = ? AND numero = ?")
    journal, verrou = [], threading.Lock()
    fin = time.time() + duree

    def travailleur(niveau):
        n = 0
        while time.time() < fin:
            n += 1
            for op, st, params in (("ecriture", ecr, (essai, niveau, n, f"v{n}")),
                                   ("lecture", lec, (essai, niveau, n))):
                t0 = time.time()
                try:
                    s.execute(st, params, execution_profile=niveau)
                    ok, err = 1, ""
                except Exception as e:  # noqa: BLE001
                    ok, err = 0, type(e).__name__
                with verrou:
                    journal.append((round(t0, 3), niveau, op, n, ok, round((time.time() - t0) * 1000, 1), err))
            time.sleep(CADENCE)

    fils = [threading.Thread(target=travailleur, args=(niv,)) for niv in NIVEAUX]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    chemin = DOSSIER / f"panne_{essai}_operations.csv"
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["t", "niveau", "operation", "numero", "succes", "latence_ms", "erreur"])
        w.writerows(sorted(journal))
    print(f"{len(journal)} opérations journalisées dans {chemin}")


def verifier(essai):
    """Après repair : chaque écriture CONFIRMÉE au client doit être lisible en ALL (aucune perte)."""
    s = bases.cassandra()
    confirmees = defaultdict(set)
    with open(DOSSIER / f"panne_{essai}_operations.csv", encoding="utf-8") as f:
        for l in csv.DictReader(f):
            if l["operation"] == "ecriture" and l["succes"] == "1":
                confirmees[l["niveau"]].add(int(l["numero"]))
    lignes = []
    for niveau in NIVEAUX:
        st = SimpleStatement("SELECT numero FROM essais_panne WHERE essai = %s AND niveau = %s", fetch_size=5000)
        presentes = {r.numero for r in s.execute(st, [essai, niveau], execution_profile="ALL")}
        perdues = confirmees[niveau] - presentes
        lignes.append({"niveau": niveau, "ecritures_confirmees": len(confirmees[niveau]),
                       "lues_en_ALL_apres_repair": len(presentes & confirmees[niveau]), "perdues": len(perdues)})
        print(lignes[-1])
    with open(DOSSIER / f"panne_{essai}_verification.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)


def analyser(essai):
    phases = []
    with open(DOSSIER / f"panne_{essai}_phases.csv", encoding="utf-8") as f:
        for l in csv.DictReader(f):
            phases.append((float(l["t"]), l["evenement"]))
    instants = dict((e, t) for t, e in phases)
    bornes = [("1. trois nœuds actifs", instants["debut"], instants["arret"]),
              ("2. un nœud arrêté", instants["arret"], instants["redemarrage"]),
              ("3. nœud redémarré", instants["redemarrage"], instants["fin_charge"])]
    stats = defaultdict(list)
    erreurs = defaultdict(lambda: defaultdict(int))
    with open(DOSSIER / f"panne_{essai}_operations.csv", encoding="utf-8") as f:
        for l in csv.DictReader(f):
            t = float(l["t"])
            for nom, a, b in bornes:
                if a <= t < b:
                    stats[(nom, l["niveau"], l["operation"])].append((int(l["succes"]), float(l["latence_ms"])))
                    if l["erreur"]:
                        erreurs[(nom, l["niveau"])][l["erreur"]] += 1
    lignes = []
    for nom, _, _ in bornes:
        for niveau in NIVEAUX:
            for op in ("ecriture", "lecture"):
                v = stats.get((nom, niveau, op), [])
                if not v:
                    continue
                lat = sorted(x[1] for x in v if x[0])
                lignes.append({"phase": nom, "niveau": niveau, "operation": op, "total": len(v),
                               "succes": sum(x[0] for x in v),
                               "taux_succes_pct": round(100 * sum(x[0] for x in v) / len(v), 1),
                               "latence_mediane_ms": round(statistics.median(lat), 1) if lat else None,
                               "latence_p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 1) if lat else None,
                               "erreurs": "; ".join(f"{k} × {n}" for k, n in erreurs[(nom, niveau)].items())
                               if op == "ecriture" else ""})
    with open(DOSSIER / f"panne_{essai}_resume.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)
    md = [f"# Expérience de panne {essai} (E4)", "",
          f"Durées des phases : 1 = {instants['arret'] - instants['debut']:.0f} s, "
          f"2 = {instants['redemarrage'] - instants['arret']:.0f} s, "
          f"3 = {instants['fin_charge'] - instants['redemarrage']:.0f} s. "
          f"`nodetool repair` : {instants.get('fin_repair', 0) - instants.get('debut_repair', 0):.0f} s."
          + (f" Nœud de nouveau joignable {instants['noeud_revenu'] - instants['redemarrage']:.0f} s après son redémarrage."
             if "noeud_revenu" in instants else ""), "",
          "| Phase | Niveau | Opération | Total | Succès | Taux (%) | Latence médiane (ms) | p95 (ms) | Erreurs |",
          "|---|---|---|---|---|---|---|---|---|"]
    for l in lignes:
        md.append("| " + " | ".join(str(l[k]) if l[k] is not None else "—" for k in l) + " |")
    try:
        with open(DOSSIER / f"panne_{essai}_verification.csv", encoding="utf-8") as f:
            ver = list(csv.DictReader(f))
        md += ["", "## Vérification après `nodetool repair` (lecture en ALL)", "",
               "| Niveau | Écritures confirmées | Relues en ALL | Perdues |", "|---|---|---|---|"]
        md += [f"| {v['niveau']} | {v['ecritures_confirmees']} | {v['lues_en_ALL_apres_repair']} | {v['perdues']} |"
               for v in ver]
    except FileNotFoundError:
        pass
    (DOSSIER / f"panne_{essai}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    action, essai = sys.argv[1], sys.argv[2]
    if action == "charger":
        charger(essai, float(sys.argv[3]))
    elif action == "verifier":
        verifier(essai)
    else:
        analyser(essai)

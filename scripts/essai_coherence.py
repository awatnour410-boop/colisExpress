"""Démonstration courte de la panne d'un nœud (utilisée par scripts/demo_panne.sh).

  python scripts/essai_coherence.py ecrire ESSAI   -> écrit puis relit une ligne en ONE, QUORUM et ALL
  python scripts/essai_coherence.py relire ESSAI   -> après le retour du nœud : relit ces lignes en ALL

demo_panne.sh l'envoie au conteneur par l'entrée standard (python - ecrire ESSAI < ce fichier) :
il fonctionne ainsi même si l'image de l'application a été construite avant lui.
N'écrit que dans la table essais_panne (jamais dans les colis).
"""
import sys
import time
from pathlib import Path

try:
    from src import bases  # PYTHONPATH=/app dans le conteneur
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src import bases  # noqa: E402

NIVEAUX = ("ONE", "QUORUM", "ALL")
REPLIQUES = {"ONE": 1, "QUORUM": 2, "ALL": 3}
ECRITURE = "INSERT INTO essais_panne (essai, niveau, numero, valeur) VALUES (?, ?, 1, 'pendant la panne')"
LECTURE = "SELECT valeur FROM essais_panne WHERE essai = ? AND niveau = ? AND numero = 1"


def _executer(session, requete, params, niveau):
    t0 = time.time()
    try:
        session.execute(requete, params, execution_profile=niveau)
        return True, f"réussie ({(time.time() - t0) * 1000:.0f} ms)"
    except Exception as e:  # noqa: BLE001 - on montre l'erreur telle quelle
        return False, f"REFUSÉE ({type(e).__name__})"


def ecrire(essai):
    s = bases.cassandra()
    ecr, lec = s.prepare(ECRITURE), s.prepare(LECTURE)
    print(f"   {'Niveau':<7} {'Répliques exigées':<18} {'Écriture':<26} Lecture")
    for niveau in NIVEAUX:
        _, e = _executer(s, ecr, (essai, niveau), niveau)
        _, l = _executer(s, lec, (essai, niveau), niveau)
        print(f"   {niveau:<7} {REPLIQUES[niveau]} sur 3{'':<12} {e:<26} {l}")
    print("   RF = 3 : avec un nœud arrêté, 2 répliques répondent. ONE (1) et QUORUM (2) passent ; "
          "ALL (3) est refusé :\n   le client le sait tout de suite, aucune écriture n'est perdue en silence.")


def relire(essai):
    s = bases.cassandra()
    lec = s.prepare(LECTURE)
    for niveau in NIVEAUX:
        lignes = list(s.execute(lec, (essai, niveau), execution_profile="ALL"))
        etat = "présente sur les 3 nœuds" if lignes else "absente (l'écriture avait été refusée)"
        print(f"   ligne écrite en {niveau:<7} : {etat}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("ecrire", "relire"):
        sys.exit(__doc__)
    {"ecrire": ecrire, "relire": relire}[sys.argv[1]](sys.argv[2])

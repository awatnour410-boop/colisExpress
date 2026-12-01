"""Démonstration : toutes les requêtes et tous les traitements dans un seul processus
(une seule connexion aux bases), appelé par scripts/demo.sh."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import cli  # noqa: E402

ETAPES = [
    ("Q6 — suivi public d'un colis (F3)", ["q6", "CX-0000001"]),
    ("Q1 — historique : ordre de réception (timeuuid) puis ordre de Lamport", ["q1", "CX-0000001"]),
    ("Q2 — colis arrivés à l'agence AG-013 le 01/10/2026", ["q2", "AG-013", "2026-10-01"]),
    ("Q7 — colis déposés à l'agence AG-024 le 01/10/2026", ["q7", "AG-024", "2026-10-01"]),
    ("Q3 — itinéraire le plus court pondéré (Dijkstra dans Neo4j, APOC)", ["q3", "AG-039", "AG-008"]),
    ("Q8 — agences voisines de AG-001", ["q8", "AG-001"]),
    ("Q9 — activité de l'agence AG-001 sur 5 jours", ["q9", "AG-001", "2026-10-20", "--jours", "5"]),
    ("Q4 — colis en souffrance (aucun scan depuis plus de 72 h, F4)", ["q4"]),
    ("Q5 — agences de transit saturées le 20/10/2026", ["q5", "2026-10-20"]),
    ("A3 — agences les plus centrales (Cypher + APOC)", ["a3"]),
    ("A1 — délai par liaison (map-reduce sur 5 000 colis)", ["a1", "--max-colis", "5000"]),
    ("Événements hors ordre : terminal, timeuuid, Lamport (5 000 colis)", ["ordre", "--max-colis", "5000"]),
    ("A2 — taux de livraison en moins de 48 h (tous les colis)", ["a2"]),
]

t0 = time.time()
for titre, args in ETAPES:
    print(f"\n\033[1;34m==== {titre}\033[0m", flush=True)
    cli.main(["--max", "8"] + args)
print(f"\n[démonstration des requêtes : {time.time() - t0:.0f} s]")

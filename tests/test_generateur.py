"""Reproductibilité du générateur (E7), sans base de données : petit réseau fabriqué."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
from generateur import Simulateur, tranche  # noqa: E402

AGENCES = ["AG-001", "AG-002", "AG-003", "AG-004"]
GRAPHE = {"AG-001": [("AG-002", 2.0), ("AG-003", 4.0)], "AG-002": [("AG-001", 2.0), ("AG-004", 1.5)],
          "AG-003": [("AG-001", 4.0), ("AG-004", 2.0)], "AG-004": [("AG-002", 1.5), ("AG-003", 2.0)]}


def generer(graine):
    sim = Simulateur(AGENCES, GRAPHE, graine, 200)
    recus, par_colis, _, _ = tranche(sim, 0, 200, {}, {})
    return [(s["numero"], s["rang"], s["event_id"], s["lamport"], s["heure_terminal"]) for s in recus]


def test_meme_graine_memes_donnees():
    assert generer(42) == generer(42)


def test_autre_graine_autres_donnees():
    assert generer(42) != generer(7)


def test_lamport_croissant_le_long_de_chaque_colis():
    sim = Simulateur(AGENCES, GRAPHE, 42, 200)
    _, par_colis, _, _ = tranche(sim, 0, 200, {}, {})
    for scans in par_colis.values():
        par_rang = sorted(scans, key=lambda s: s["rang"])
        valeurs = [s["lamport"] for s in par_rang]
        assert valeurs == sorted(valeurs) and len(set(valeurs)) == len(valeurs)

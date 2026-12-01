"""Tests unitaires de l'horloge de Lamport (sans base de données)."""
import random

from src.lamport import HorlogeLamport, cle_lamport, scanner


def test_evenement_local_incremente():
    h = HorlogeLamport()
    assert [h.evenement_local() for _ in range(3)] == [1, 2, 3]


def test_reception_prend_le_maximum_plus_un():
    h = HorlogeLamport(5)
    assert h.recevoir(2) == 6          # horloge locale en avance
    assert h.recevoir(40) == 41        # message en avance : on rattrape


def test_trajet_d_un_colis_toujours_croissant():
    """Quel que soit l'état des terminaux, chaque scan d'un colis dépasse le précédent."""
    rng = random.Random(1)
    compteurs = {f"T-{k}": rng.randint(0, 500) for k in range(10)}   # horloges désynchronisées
    etiquette, valeurs = 0, []
    for _ in range(8):
        etiquette = scanner(compteurs, f"T-{rng.randint(0, 9)}", etiquette)
        valeurs.append(etiquette)
    assert valeurs == sorted(valeurs) and len(set(valeurs)) == len(valeurs)


def test_ordre_total_departage_par_terminal():
    assert sorted([(5, "T-2"), (5, "T-1"), (3, "T-9")], key=lambda x: cle_lamport(*x)) == \
        [(3, "T-9"), (5, "T-1"), (5, "T-2")]

"""Tests unitaires de la comparaison des ordres (sans base de données).

Chaque événement fabriqué imite une ligne de evenements_par_colis :
rang réel (vérité du simulateur), heure du terminal, timeuuid de réception, Lamport, terminal.
"""
from collections import namedtuple
from datetime import datetime, timedelta

from cassandra.util import uuid_from_time

from src.ordre import inversions, ordres

Ligne = namedtuple("Ligne", "rang_reel horodatage_terminal event_id lamport terminal_id")
T0 = datetime(2026, 11, 1, 8, 0)


def ligne(rang, terminal_min, recu_min, lamport, terminal="T-001-01"):
    return Ligne(rang, T0 + timedelta(minutes=terminal_min),
                 uuid_from_time(T0 + timedelta(minutes=recu_min)), lamport, terminal)


def test_colis_normal_les_trois_ordres_sont_justes():
    evts = [ligne(1, 0, 1, 1), ligne(2, 60, 61, 4), ligne(3, 120, 121, 9)]
    reel, par = ordres(evts)
    assert all(o == reel for o in par.values())


def test_scan_transmis_en_retard_trompe_le_timeuuid():
    # l'événement 2 est reçu APRÈS le 3 (terminal hors ligne) : ordre de la table = ordre de réception
    evts = sorted([ligne(1, 0, 1, 1), ligne(2, 60, 300, 4), ligne(3, 120, 121, 9)],
                  key=lambda e: e.event_id.time)
    reel, par = ordres(evts)
    assert par["timeuuid"] == [1, 3, 2] and par["lamport"] == reel and par["terminal"] == reel
    assert inversions(par["timeuuid"]) == 1


def test_horloge_de_terminal_decalee_trompe_l_horodatage():
    # le terminal du scan 2 retarde de 3 h : son heure passe avant celle du scan 1
    evts = [ligne(1, 0, 1, 1), ligne(2, 60 - 180, 61, 4), ligne(3, 120, 121, 9)]
    reel, par = ordres(evts)
    assert par["terminal"] == [2, 1, 3] and par["lamport"] == reel and par["timeuuid"] == reel

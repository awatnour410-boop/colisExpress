import datetime as dt

import pytest
from cassandra.cluster import Cluster

from ordre_evenements import verifier, lire_colis


def h(minutes):
    """Une heure de référence + un nombre de minutes (pour fabriquer des exemples)."""
    return dt.datetime(2026, 11, 1, 8, 0) + dt.timedelta(minutes=minutes)


# =====================================================================
# PARTIE 1 : tests sur des exemples fabriqués (sans base de données)
# Chaque événement = (lamport, type, agence, heure_terminal, event_id)
# =====================================================================

def test_colis_normal():
    # Reçu dans l'ordre, horloges croissantes : aucun désordre
    evts = [(1, "DEPOT", "AG-001", h(0), None),
            (2, "TRANSIT", "AG-002", h(60), None),
            (3, "ARRIVEE", "AG-003", h(120), None)]
    assert verifier(evts) == (False, False)


def test_reception_en_desordre():
    # L'événement 3 est reçu AVANT le 2 : le 2 est arrivé en retard
    evts = [(1, "DEPOT", "AG-001", h(0), None),
            (3, "ARRIVEE", "AG-003", h(120), None),
            (2, "TRANSIT", "AG-002", h(60), None)]
    assert verifier(evts) == (True, False)


def test_horloge_incoherente():
    # Reçu dans l'ordre, mais le terminal de l'événement 2 affiche une heure
    # AVANT celle de l'événement 1 : son horloge est en retard
    evts = [(1, "DEPOT", "AG-001", h(0), None),
            (2, "TRANSIT", "AG-002", h(-3), None),
            (3, "ARRIVEE", "AG-003", h(120), None)]
    assert verifier(evts) == (False, True)


# =====================================================================
# PARTIE 2 : tests sur les vraies données de Cassandra (3000 colis)
# =====================================================================

@pytest.fixture(scope="module")
def colis():
    """Lit 3000 colis dans Cassandra une seule fois, pour tous les tests."""
    cluster = Cluster(["127.0.0.1"], port=9042,
                  protocol_version=5,
                  connect_timeout=60,
                  control_connection_timeout=60,
                  schema_metadata_enabled=False,
                  token_metadata_enabled=False)
    session.default_timeout = 600
    donnees = lire_colis(session, 3000)
    cluster.shutdown()
    return donnees


def test_lamport_est_une_suite_sans_trou(colis):
    # Pour chaque colis, les compteurs Lamport sont 1, 2, 3 ... n
    for numero, evts in colis:
        assert sorted(e[0] for e in evts) == list(range(1, len(evts) + 1)), numero


def test_premier_evenement_logique_est_un_depot(colis):
    # L'événement de Lamport 1 est toujours le dépôt
    for numero, evts in colis:
        premier = min(evts, key=lambda e: e[0])
        assert premier[1] == "DEPOT", numero


def test_livraison_apres_arrivee(colis):
    # Si un colis a une ARRIVEE et une LIVRAISON, la livraison vient après
    for numero, evts in colis:
        lamport = {e[1]: e[0] for e in evts if e[1] in ("ARRIVEE", "LIVRAISON")}
        if len(lamport) == 2:
            assert lamport["LIVRAISON"] > lamport["ARRIVEE"], numero


def test_le_generateur_cree_du_desordre_de_reception(colis):
    # Le générateur doit bien simuler des événements reçus en retard
    nb = sum(1 for _, evts in colis if verifier(evts)[0])
    assert nb > 0
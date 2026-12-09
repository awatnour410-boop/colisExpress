"""Tests d'intégration sur le vrai cluster (3 nœuds Cassandra RF = 3 + Neo4j).

Lancer dans le conteneur de l'application :  docker compose exec app python -m pytest
Données attendues : jeu généré avec la graine 42 (au moins le jeu de démonstration).
"""
import threading
from datetime import timedelta

import pytest

from src import bases, ordre, reacheminement, requetes, scans

pytestmark = pytest.mark.integration


def test_q1_historique_et_lamport(keyspace):
    h = requetes.historique("CX-0000001", keyspace)
    assert h["reception"], "colis CX-0000001 absent : charger les données (scripts/init.py)"
    assert h["lamport"][0]["type"] == "DEPOT"
    valeurs = [e["lamport"] for e in h["lamport"]]
    assert valeurs == sorted(valeurs)


def test_q2_arrivees_coherentes_avec_l_historique(keyspace):
    """Chaque colis renvoyé par Q2 a bien une ARRIVEE dans cette agence (dénormalisation cohérente)."""
    premier = requetes.historique("CX-0000001", keyspace)["lamport"]
    arrivee = next(e for e in premier if e["type"] == "ARRIVEE")
    jour = arrivee["recu"].date()
    colis = requetes.colis_du_jour(arrivee["agence"], jour, "ARRIVEE", keyspace)
    assert "CX-0000001" in {c["numero"] for c in colis}
    for c in colis[:20]:
        evts = requetes.historique(c["numero"], keyspace)["reception"]
        assert any(e["type"] == "ARRIVEE" and e["agence"] == arrivee["agence"] for e in evts)


def test_q3_dijkstra_neo4j_identique_au_calcul_python():
    """apoc.algo.dijkstra (dans Neo4j) donne le même chemin que l'algorithme du générateur."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
    from generateur import Simulateur, lire_reseau
    agences, graphe = lire_reseau()
    sim = Simulateur(agences, graphe, 42, 1)
    for dep, arr in [("AG-039", "AG-008"), ("AG-044", "AG-025"), ("AG-001", "AG-032")]:
        neo = requetes.itineraire(dep, arr)
        chemin, etapes = sim.chemin(dep, arr)
        assert neo["chemin"] == chemin
        assert neo["duree"] == pytest.approx(sum(etapes))


def test_q4_colis_en_souffrance(keyspace):
    r = requetes.colis_en_souffrance(keyspace=keyspace, limite=50)
    assert r["total"] > 0
    for c in r["colis"][:20]:
        assert c["heures_sans_scan"] > 72
        st = requetes.statut(c["numero"], keyspace)
        assert st and not st["livre"]


def test_q5_agences_saturees(keyspace):
    reference = requetes.date_reference(keyspace)
    r = requetes.agences_saturees((reference - timedelta(days=10)).date(), keyspace=keyspace)
    assert len(r["hubs"]) == 10
    for h in r["hubs"]:
        assert h["saturee"] == (h["transit"] > r["facteur"] * r["moyenne"])


def test_lamport_donne_l_ordre_reel_sur_les_donnees(keyspace):
    r = ordre.comparer(max_colis=2000, keyspace=keyspace)
    assert r["colis"] > 0
    assert r["colis_mal_ordonnes"]["lamport"] == 0
    assert r["colis_mal_ordonnes"]["terminal"] > 0       # la dérive simulée trompe l'horodatage
    assert r["colis_mal_ordonnes"]["timeuuid"] > 0       # les scans en retard trompent la réception


def test_reacheminement_quand_une_liaison_est_coupee(keyspace):
    """Pour aller plus loin (trinôme) : AG-039 -> AG-008 passe par AG-035–AG-015 (Q3).
    Liaison coupée : Dijkstra prend un autre chemin, jamais plus court, qui évite la liaison ;
    chaque colis concerné reçoit un nouvel itinéraire. Rétablie : chemin d'origine."""
    origine = requetes.itineraire("AG-039", "AG-008")
    assert reacheminement._emprunte(origine["chemin"], "AG-035", "AG-015")
    try:
        r = reacheminement.reacheminer("AG-035", "AG-015", keyspace, garder_coupee=True, journaliser=False)
        detour = requetes.itineraire("AG-039", "AG-008")
        assert detour is not None
        assert not reacheminement._emprunte(detour["chemin"], "AG-035", "AG-015")
        assert detour["duree"] >= origine["duree"]
        assert {x["de"] for x in reacheminement.coupees()} <= {"AG-035", "AG-015"}
        for couple in r["couples"]:
            assert "AG-035 → AG-015" not in couple["nouveau"] and "AG-015 → AG-035" not in couple["nouveau"]
            if couple["surcout_h"] is not None:
                assert couple["surcout_h"] >= 0
    finally:
        reacheminement.retablir("AG-035", "AG-015")
    assert requetes.itineraire("AG-039", "AG-008")["chemin"] == origine["chemin"]
    assert reacheminement.coupees() == []


SCANS_SIMULTANES = 6


@pytest.mark.parametrize("avec_lwt", [
    pytest.param(False, marks=pytest.mark.xfail(strict=True, reason="course démontrée : mises à jour perdues")),
    True,
], ids=["sans_lwt", "avec_lwt"])
def test_course_sur_le_scan_d_un_colis(keyspace, avec_lwt):
    """6 postes scannent le même colis au même instant. Attendu : 6 valeurs de Lamport distinctes
    (2 à 7) et une étiquette finale à 7. Sans LWT, plusieurs postes lisent la même étiquette :
    doublons et mise à jour perdue (le test échoue, c'est la démonstration). Avec LWT, il passe."""
    numero = scans.creer_colis("AG-001", keyspace=keyspace)
    try:
        depart = threading.Barrier(SCANS_SIMULTANES)
        valeurs, erreurs = [], []

        def poste():
            depart.wait()
            try:
                valeurs.append(scans.enregistrer_scan(numero, "TRANSIT", "AG-002", lwt=avec_lwt,
                                                      pause=0.3, keyspace=keyspace))
            except Exception as e:  # noqa: BLE001
                erreurs.append(e)

        fils = [threading.Thread(target=poste) for _ in range(SCANS_SIMULTANES)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        assert not erreurs
        lus = bases.cassandra(keyspace).execute(
            "SELECT lamport FROM evenements_par_colis WHERE numero_suivi = %s", [numero],
            execution_profile=bases.PROFIL_STATUT)
        lamports = sorted(r.lamport for r in lus)
        etiquette = requetes.statut(numero, keyspace)["lamport"]
        assert lamports == list(range(1, SCANS_SIMULTANES + 2)), lamports
        assert etiquette == SCANS_SIMULTANES + 1
    finally:
        scans.supprimer_colis(numero, keyspace=keyspace)

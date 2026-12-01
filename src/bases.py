"""Connexions à Cassandra et à Neo4j.

Tous les paramètres viennent des variables d'environnement (fichier .env, exigence E11) :
aucun mot de passe n'est écrit dans le code.

Niveaux de cohérence (chapitre 5, §5.7) : un profil par type de donnée,
choisi avec les questions C1 à C5 du cours.
"""
import os

from cassandra import ConsistencyLevel as CL
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy
from neo4j import GraphDatabase

KEYSPACE = os.environ.get("CASSANDRA_KEYSPACE", "colisexpress")
DC_LOCAL = "dc1"

# Profils de cohérence (N = 3 copies) :
#  - EVENEMENT : un scan est un ajout seul (C3), on ne refuse jamais un scan en panne (C4 : AP) -> ONE
#  - SUIVI     : suivi public, aucune décision irréversible (C1 non) -> ONE, cohérence à terme
#  - STATUT    : état courant et étiquette de Lamport, écritures concurrentes (C2) -> QUORUM
#                et LWT (Paxos, SERIAL) pour les mises à jour conditionnelles
#  - ANALYSE   : parcours complets pour les traitements analytiques -> ONE, délai long
#  - QUORUM / ALL : utilisés par l'expérience de panne
PROFIL_EVENEMENT = "evenement"
PROFIL_SUIVI = "suivi"
PROFIL_STATUT = "statut"
PROFIL_ANALYSE = "analyse"


def _profil(niveau, delai=20.0, serial=None):
    return ExecutionProfile(
        load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=DC_LOCAL)),
        consistency_level=niveau,
        serial_consistency_level=serial,
        request_timeout=delai,
    )


def profils():
    return {
        EXEC_PROFILE_DEFAULT: _profil(CL.QUORUM, serial=CL.SERIAL),
        PROFIL_EVENEMENT: _profil(CL.ONE),
        PROFIL_SUIVI: _profil(CL.ONE),
        PROFIL_STATUT: _profil(CL.QUORUM, serial=CL.SERIAL),
        PROFIL_ANALYSE: _profil(CL.ONE, delai=600.0),
        "ONE": _profil(CL.ONE, delai=5.0),
        "QUORUM": _profil(CL.QUORUM, delai=5.0),
        "ALL": _profil(CL.ALL, delai=5.0),
    }


def hotes():
    return [h.strip() for h in os.environ.get("CASSANDRA_HOSTS", "cassandra1").split(",") if h.strip()]


def nouveau_cluster(utilisateur=None, mot_de_passe=None):
    """Cluster Cassandra authentifié (rôle applicatif par défaut)."""
    utilisateur = utilisateur or os.environ["CASSANDRA_APP_USER"]
    mot_de_passe = mot_de_passe or os.environ["CASSANDRA_APP_PASSWORD"]
    return Cluster(
        hotes(), port=9042, protocol_version=5,
        auth_provider=PlainTextAuthProvider(utilisateur, mot_de_passe),
        execution_profiles=profils(),
        connect_timeout=30, control_connection_timeout=30,
    )


_sessions = {}
_driver = None


def cassandra(keyspace=None):
    """Session Cassandra (une par keyspace et par processus), réutilisée ensuite."""
    keyspace = keyspace or KEYSPACE
    if keyspace not in _sessions:
        _sessions[keyspace] = nouveau_cluster().connect(keyspace)
    return _sessions[keyspace]


def neo4j():
    """Pilote Neo4j (un par processus)."""
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://neo4j:7687"),
            auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
    return _driver


def cypher(requete, **parametres):
    """Exécute une requête Cypher et renvoie la liste des lignes (dictionnaires)."""
    with neo4j().session() as s:
        return [r.data() for r in s.run(requete, **parametres)]

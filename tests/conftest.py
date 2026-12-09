"""Configuration commune des tests.

- Tests unitaires : sans base de données.
- Tests d'intégration (marqueur « integration ») : sur le vrai cluster, dans le conteneur app :
    docker compose exec app python -m pytest
  Ils utilisent le keyspace TEST_KEYSPACE (par défaut le keyspace principal) et sont
  ignorés si les variables de connexion (.env) sont absentes.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def pytest_collection_modifyitems(config, items):
    if os.environ.get("CASSANDRA_APP_USER"):
        return
    saut = pytest.mark.skip(reason="variables .env absentes : lancer dans le conteneur app")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(saut)


@pytest.fixture(scope="session")
def keyspace():
    return os.environ.get("TEST_KEYSPACE") or os.environ.get("CASSANDRA_KEYSPACE", "colisexpress")

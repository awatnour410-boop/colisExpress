#!/bin/sh
# Démonstration de bout en bout de ColisExpress (moins de 5 minutes), à lancer après « docker compose up -d ».
# Les requêtes passent par la CLI (src/cli.py), toutes dans un seul processus : scripts/demo.py.
set -e
cd "$(dirname "$0")/.."
titre() { printf '\n\033[1;34m==== %s\033[0m\n' "$1"; }

titre "Attente de l'application (initialisation : rôles, schéma, réseau, données)"
i=0
until docker compose exec -T app python -c "from src import requetes; requetes.statut('CX-0000001')" >/dev/null 2>&1; do
  i=$((i + 1)); [ "$i" -gt 120 ] && { echo "Application non prête : voir docker compose logs init app"; exit 1; }
  sleep 5
done
docker compose ps --format 'table {{.Service}}\t{{.Status}}'

titre "Cluster Cassandra : 3 nœuds, keyspace en RF = 3"
docker compose exec -T cassandra1 nodetool status colisexpress | grep -E '^(UN|DN|--)'

docker compose exec -T app python scripts/demo.py

titre "Interface web : http://localhost:8000 (suivi public sans connexion ; espace siège : compte « Colis Express »)"

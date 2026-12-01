#!/bin/sh
# Démonstration de bout en bout de ColisExpress (moins de 5 minutes), à lancer après « docker compose up -d ».
# Toutes les commandes passent par la CLI du conteneur app : python -m src.cli <commande>.
set -e
cd "$(dirname "$0")/.."
CLI="docker compose exec -T app python -m src.cli --max 8"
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

titre "Q6 — suivi public d'un colis (F3)"
$CLI q6 CX-0000001
titre "Q1 — historique : ordre de réception (timeuuid) puis ordre de Lamport"
$CLI q1 CX-0000001
titre "Q2 — colis arrivés à l'agence AG-013 le 01/10/2026"
$CLI q2 AG-013 2026-10-01
titre "Q7 — colis déposés à l'agence AG-024 le 01/10/2026"
$CLI q7 AG-024 2026-10-01
titre "Q3 — itinéraire le plus court pondéré (Dijkstra dans Neo4j, APOC)"
$CLI q3 AG-039 AG-008
titre "Q8 — agences voisines de AG-001"
$CLI q8 AG-001
titre "Q9 — activité de l'agence AG-001 sur 5 jours"
$CLI q9 AG-001 2026-10-20 --jours 5
titre "Q4 — colis en souffrance (aucun scan depuis plus de 72 h, F4)"
$CLI q4
titre "Q5 — agences de transit saturées le 20/10/2026"
$CLI q5 2026-10-20
titre "A3 — agences les plus centrales (Cypher + APOC)"
$CLI a3
titre "A1 — délai par liaison (map-reduce sur 5 000 colis)"
$CLI a1 --max-colis 5000
titre "Événements hors ordre : terminal, timeuuid, Lamport (5 000 colis)"
$CLI ordre --max-colis 5000
titre "A2 — taux de livraison en moins de 48 h (tous les colis)"
$CLI a2

titre "Interface web : http://localhost:8000 (suivi public sans connexion ; espace siège : compte « Colis Express »)"

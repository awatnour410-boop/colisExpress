#!/bin/sh
# Charge N colis (500 000 par défaut, graine 42) dans le keyspace principal.
# Reprenable : relancer la même commande reprend à la dernière tranche confirmée
# (point de reprise dans data/reprise/). Durée mesurée : environ 49 colis/s sur un portable.
#   ./scripts/seed.sh                  # 500 000 colis
#   ./scripts/seed.sh 20000            # autre volume
#   setsid nohup ./scripts/seed.sh > data/reprise/seed.log 2>&1 &    # en tâche détachée
set -e
cd "$(dirname "$0")/.."
N="${1:-500000}"
mkdir -p data/reprise
exec docker compose run --rm -T --no-deps init python data/generateur.py --colis "$N" --graine "${GRAINE:-42}"

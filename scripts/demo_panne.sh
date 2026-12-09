#!/bin/bash
# Démonstration en direct : un nœud Cassandra tombe, les deux autres continuent de servir (2 à 4 min).
# Usage : ./scripts/demo_panne.sh [cassandra3]
# Dans un terminal, le script attend « Entrée » avant chaque étape (le temps d'expliquer au jury).
# Version longue et mesurée (charge continue, 3 phases, tableau) : ./scripts/panne.sh
set -u
cd "$(dirname "$0")/.."
NOEUD="${1:-cassandra3}"
TEMOIN=cassandra1; [ "$NOEUD" = cassandra1 ] && TEMOIN=cassandra2
ESSAI="demo-$(date +%Y%m%d-%H%M%S)"

etape() {
  echo; echo "== $1"
  if [ -t 0 ]; then read -r -p "   (Entrée pour lancer) " _; fi
}
statut() { docker compose exec -T "$TEMOIN" nodetool status colisexpress 2>/dev/null | grep -E '^(Status|[UD][NLJM] )'; }

etape "1. Avant la panne : 3 nœuds UN (Up, Normal), RF = 3 : chaque nœud a une copie de toutes les données"
statut

etape "2. Panne brutale de $NOEUD (docker compose kill : le processus est tué, comme une coupure de courant)"
docker compose kill "$NOEUD"
for _ in $(seq 1 30); do statut | grep -q '^DN' && break; sleep 2; done
echo "   Vu depuis $TEMOIN :"
statut

etape "3. Les deux nœuds restants répondent : suivi d'un colis, historique, page web"
docker compose exec -T app python -m src.cli q6 CX-0000001
docker compose exec -T app python -m src.cli --max 3 q1 CX-0000001 | head -8
curl -s -o /dev/null -w "   Suivi public sur le site : HTTP %{http_code}\n" "http://localhost:${APP_PORT:-8000}/?numero=CX-0000001"

etape "4. Écriture puis lecture aux trois niveaux de cohérence, nœud toujours arrêté"
docker compose exec -T app python - ecrire "$ESSAI" < scripts/essai_coherence.py

etape "5. Retour de $NOEUD : il rattrape les écritures manquées (hints), puis nodetool repair"
docker compose start "$NOEUD"
debut=$(date +%s)
until [ "$(statut | grep -c '^UN')" = 3 ]; do
  if [ $(( $(date +%s) - debut )) -gt 300 ]; then echo "   $NOEUD n'est pas revenu en 5 min"; exit 1; fi
  sleep 5
done
echo "   $NOEUD de nouveau UN après $(( $(date +%s) - debut )) s"
statut
docker compose exec -T "$NOEUD" nodetool repair -full colisexpress essais_panne >/dev/null && echo "   repair terminé"

etape "6. Vérification en ALL (les 3 nœuds doivent répondre) : rien n'est perdu"
docker compose exec -T app python - relire "$ESSAI" < scripts/essai_coherence.py
echo; echo "Fin de la démonstration (essai $ESSAI, table essais_panne)."

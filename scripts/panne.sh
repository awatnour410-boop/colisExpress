#!/bin/sh
# Expérience de panne (E4, fiche P11) : arrêt brutal d'un nœud Cassandra PENDANT une charge
# d'écritures et de lectures en ONE, QUORUM et ALL, redémarrage, nodetool repair, vérification.
# Résultats : docs/rapport/resultats/panne_<essai>*.csv et panne_<essai>.md
# Durées par défaut : 40 s normal, 60 s nœud arrêté, 120 s après redémarrage (le nœud met 60 à 90 s à revenir).
set -e
cd "$(dirname "$0")/.."
ESSAI="${ESSAI:-$(date +%Y%m%d_%H%M)}"
NOEUD="${NOEUD:-cassandra3}"
T1="${T1:-40}"; T2="${T2:-60}"; T3="${T3:-120}"
R=docs/rapport/resultats
PHASES="$R/panne_${ESSAI}_phases.csv"
mkdir -p "$R"
horloge() { python3 -c 'import time; print(f"{time.time():.3f}")'; }

echo "t,evenement" > "$PHASES"
echo "== Essai $ESSAI : charge de $((T1 + T2 + T3)) s, arrêt de $NOEUD après $T1 s"
echo "$(horloge),debut" >> "$PHASES"
docker compose exec -T app python scripts/charge_panne.py charger "$ESSAI" "$((T1 + T2 + T3))" &
CHARGE=$!
sleep "$T1"
echo "== Arrêt brutal de $NOEUD (docker kill)"
echo "$(horloge),arret" >> "$PHASES"
docker compose kill "$NOEUD"
sleep "$T2"
echo "== Redémarrage de $NOEUD"
echo "$(horloge),redemarrage" >> "$PHASES"
docker compose start "$NOEUD"
( until docker compose exec -T "$NOEUD" bash -c '</dev/tcp/127.0.0.1/9042' 2>/dev/null; do sleep 2; done
  echo "$(horloge),noeud_revenu" >> "$PHASES" ) &
wait "$CHARGE"
echo "$(horloge),fin_charge" >> "$PHASES"
echo "== Attente du retour de $NOEUD (UN)"
until docker compose exec -T "$NOEUD" bash -c '</dev/tcp/127.0.0.1/9042' 2>/dev/null; do sleep 5; done
docker compose exec -T cassandra1 nodetool status | grep -E '^(UN|DN|UJ)'
echo "== nodetool repair sur $NOEUD (table de l'expérience)"
echo "$(horloge),debut_repair" >> "$PHASES"
docker compose exec -T "$NOEUD" nodetool repair -full colisexpress essais_panne
echo "$(horloge),fin_repair" >> "$PHASES"
echo "== Vérification : chaque écriture confirmée est-elle relue en ALL ?"
docker compose exec -T app python scripts/charge_panne.py verifier "$ESSAI"
docker compose exec -T app python scripts/charge_panne.py analyser "$ESSAI"

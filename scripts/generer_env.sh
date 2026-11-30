#!/bin/sh
# Crée .env à partir de .env.example en remplaçant chaque valeur « a-changer-… »
# par une valeur aléatoire. N'affiche aucun secret. Ne touche pas à un .env existant.
set -e
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env existe déjà : rien à faire."
  exit 0
fi
umask 077
while IFS= read -r ligne; do
  case "$ligne" in
    *=a-changer-*)
      valeur=$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | cut -c1-24)
      echo "${ligne%%=*}=${valeur}"
      ;;
    *)
      echo "$ligne"
      ;;
  esac
done < .env.example > .env
echo ".env créé avec des valeurs aléatoires (non affichées)."

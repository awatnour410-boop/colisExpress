#!/bin/sh
# Démarrage de l'application web dans le conteneur « app ».
# Les comptes sont créés sans afficher aucun mot de passe :
#  - le siège reçoit le mot de passe DJANGO_SIEGE_PASSWORD de .env ;
#  - chaque agence reçoit un mot de passe aléatoire, écrit seulement dans data/reprise/comptes_agences.csv.
set -e
cd /app/src/web
python manage.py migrate --noinput
# Hachage PBKDF2 (lent, volontairement) : les comptes sont créés en arrière-plan,
# le suivi public est disponible tout de suite ; la connexion l'est dès que les comptes existent.
(
  python manage.py creer_comptes --reinitialiser siege --mot-de-passe-env DJANGO_SIEGE_PASSWORD \
      --silencieux --csv /tmp/siege.csv 2>/dev/null \
  || { python manage.py creer_comptes --silencieux --csv /app/data/reprise/comptes_agences.csv; \
       python manage.py creer_comptes --reinitialiser siege --mot-de-passe-env DJANGO_SIEGE_PASSWORD \
           --silencieux --csv /tmp/siege.csv; }
  python manage.py creer_comptes --silencieux --csv /app/data/reprise/comptes_agences.csv
  rm -f /tmp/siege.csv
) &
# Serveur de développement de Django (démonstration locale, pas de production)
exec python manage.py runserver 0.0.0.0:8000

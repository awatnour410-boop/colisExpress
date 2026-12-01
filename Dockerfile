# Image de l'application ColisExpress (interface web, CLI, générateur, scripts).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Dépendances. docker/wheels/ peut contenir des wheels déjà téléchargées (connexion lente) :
# on essaie d'abord sans réseau ; si le dossier est vide (machine neuve), pip passe par PyPI.
COPY requirements.txt /tmp/requirements.txt
COPY docker/wheels/ /tmp/wheels/
RUN (pip install --no-cache-dir --no-index --find-links /tmp/wheels -r /tmp/requirements.txt \
     || pip install --no-cache-dir --retries 10 --timeout 120 --find-links /tmp/wheels -r /tmp/requirements.txt) \
    && rm -rf /tmp/wheels /tmp/requirements.txt \
    && useradd --uid 1000 --create-home colis

COPY --chown=1000:1000 . .
RUN mkdir -p data/reprise docs/rapport/resultats && chown -R 1000:1000 data docs

USER 1000
EXPOSE 8000
CMD ["sh", "scripts/demarrer_app.sh"]

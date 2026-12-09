"""Réglages de test : identiques au projet, avec un hachage rapide des mots de passe.
PBKDF2 (1 million d'itérations) rendait la suite de tests très lente (614 s, bug B7)."""
from .settings import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

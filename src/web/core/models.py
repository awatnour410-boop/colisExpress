# core/models.py : les comptes qui ont le droit de se connecter.
# Un compte par agence (nom de l'agence + mot de passe unique)
# et un compte pour Colis Express (le siège).
# Le mot de passe n'est JAMAIS gardé en clair : seulement son empreinte (hash).

from django.contrib.auth.hashers import check_password, make_password
from django.db import models


class CompteAgence(models.Model):
    ROLES = [
        ('agence', 'Agence'),
        ('siege', 'Colis Express (siège)'),
    ]

    nom = models.CharField(max_length=120, unique=True)      # ex : « Agence Centre 1 »
    code_agence = models.CharField(max_length=10, blank=True)  # ex : « AG-001 » (vide pour le siège)
    role = models.CharField(max_length=10, choices=ROLES, default='agence')
    mot_de_passe = models.CharField(max_length=128)          # hash, pas le vrai mot de passe
    actif = models.BooleanField(default=True)                # décocher = l'accès est coupé
    cree_le = models.DateTimeField(auto_now_add=True)
    derniere_connexion = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['role', 'code_agence']

    def __str__(self):
        return self.nom

    def definir_mot_de_passe(self, mot_de_passe):
        self.mot_de_passe = make_password(mot_de_passe)

    def verifier_mot_de_passe(self, mot_de_passe):
        return check_password(mot_de_passe, self.mot_de_passe)

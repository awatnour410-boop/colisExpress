# Liste les comptes (les mots de passe ne peuvent pas être relus : ils sont en hash).
#   python manage.py lister_comptes
from django.core.management.base import BaseCommand

from core.models import CompteAgence


class Command(BaseCommand):
    help = "Liste les comptes"

    def handle(self, *args, **options):
        for c in CompteAgence.objects.all():
            etat = "actif" if c.actif else "BLOQUÉ"
            print(f"{c.role:<7} {c.code_agence or '-':<8} {c.nom:<28} {etat}")

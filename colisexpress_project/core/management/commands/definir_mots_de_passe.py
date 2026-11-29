# Lit mes_mots_de_passe.csv (code;mot_de_passe) et change les mots de passe.
#   python manage.py definir_mots_de_passe
import csv

from django.core.management.base import BaseCommand

from core.models import CompteAgence


class Command(BaseCommand):
    help = "Applique les mots de passe du fichier mes_mots_de_passe.csv"

    def handle(self, *args, **options):
        deja_pris = set()
        with open('mes_mots_de_passe.csv', encoding='utf-8-sig') as f:
            for ligne in csv.reader(f, delimiter=';'):
                if len(ligne) < 2:
                    continue
                code, mdp = ligne[0].strip(), ligne[1].strip()
                if mdp in deja_pris:
                    print("ATTENTION : mot de passe déjà utilisé par une autre agence :", code)
                    continue
                if code.lower() == 'siege':
                    compte = CompteAgence.objects.filter(role='siege').first()
                else:
                    compte = CompteAgence.objects.filter(code_agence__iexact=code).first()
                if compte is None:
                    print("Compte introuvable :", code)
                    continue
                compte.definir_mot_de_passe(mdp)
                compte.save()
                deja_pris.add(mdp)
                print("OK :", compte.nom)

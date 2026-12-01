# Crée les comptes de connexion : un par agence (lues dans Neo4j) + Colis Express.
#
#   python manage.py creer_comptes                       -> crée les comptes manquants
#   python manage.py creer_comptes --reinitialiser AG-001 siege
#   python manage.py creer_comptes --reinitialiser AG-001 --mot-de-passe MonMotDePasse
#
# Les mots de passe sont affichés UNE SEULE FOIS (et écrits dans
# comptes_a_distribuer.csv). En base, seul le hash est gardé.

import csv
import secrets

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import donnees as d
from core.models import CompteAgence

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"      # sans i, l, o, 0, 1 (confusions)
NOM_SIEGE = "Colis Express"


def mot_de_passe_aleatoire():
    """Forme : xxxx-xxxx-xxxx (12 caractères tirés au hasard)."""
    return '-'.join(''.join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))


class Command(BaseCommand):
    help = "Crée les comptes des agences et de Colis Express (mots de passe uniques)."

    def add_arguments(self, parser):
        parser.add_argument('--reinitialiser', nargs='+', metavar='CODE',
                            help="Nouveau mot de passe pour ces comptes (ex : AG-001 siege)")
        parser.add_argument('--mot-de-passe', dest='mot_de_passe',
                            help="Mot de passe choisi (un seul compte à la fois)")
        parser.add_argument('--mot-de-passe-env', dest='mot_de_passe_env', metavar='VARIABLE',
                            help="Lire le mot de passe dans cette variable d'environnement (.env)")
        parser.add_argument('--silencieux', action='store_true',
                            help="N'afficher aucun mot de passe (ils ne sont écrits que dans le CSV)")
        parser.add_argument('--csv', default=str(settings.BASE_DIR / 'comptes_a_distribuer.csv'),
                            help="Fichier où écrire les mots de passe créés")

    def handle(self, *args, **opts):
        if opts.get('mot_de_passe_env'):
            import os
            opts['mot_de_passe'] = os.environ.get(opts['mot_de_passe_env']) or None
            if not opts['mot_de_passe']:
                raise CommandError(f"Variable {opts['mot_de_passe_env']} absente ou vide.")
        cibles = opts['reinitialiser']
        if opts['mot_de_passe'] and not (cibles and len(cibles) == 1):
            raise CommandError("--mot-de-passe demande --reinitialiser avec UN seul compte.")

        crees = []                                   # [(nom, code, mot de passe, action)]
        if cibles:
            for cible in cibles:
                crees.append(self._reinitialiser(cible, opts['mot_de_passe']))
        else:
            crees = self._creer_manquants()

        if not crees:
            self.stdout.write("Rien à faire : tous les comptes existent déjà.")
            return

        with open(opts['csv'], 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['Nom (à saisir)', 'Code', 'Mot de passe', 'Action'])
            w.writerows(crees)

        if opts['silencieux']:
            self.stdout.write(f"{len(crees)} compte(s) prêt(s) ; mots de passe non affichés.")
            return
        self.stdout.write(self.style.SUCCESS(f"\n{len(crees)} compte(s) :\n"))
        for nom, code, mdp, action in crees:
            self.stdout.write(f"  {nom:<26} {code or '-':<8} {mdp}   ({action})")
        self.stdout.write(self.style.WARNING(
            f"\nMots de passe écrits dans {opts['csv']}.\n"
            "Donne chaque mot de passe à son agence, puis SUPPRIME ce fichier."))

    # ---------------------------------------------------------------
    def _creer_manquants(self):
        agences = d.agences()
        if not agences:
            raise CommandError("Neo4j ne répond pas (aucune agence lue). "
                               "Démarre-le : docker start colisexpress_neo4j")
        crees = []
        if not CompteAgence.objects.filter(role='siege').exists():
            mdp = mot_de_passe_aleatoire()
            c = CompteAgence(nom=NOM_SIEGE, role='siege')
            c.definir_mot_de_passe(mdp)
            c.save()
            crees.append((NOM_SIEGE, '', mdp, 'créé'))
        for a in agences:
            if CompteAgence.objects.filter(code_agence=a['code']).exists():
                continue
            mdp = mot_de_passe_aleatoire()
            c = CompteAgence(nom=a['nom'], code_agence=a['code'], role='agence')
            c.definir_mot_de_passe(mdp)
            c.save()
            crees.append((a['nom'], a['code'], mdp, 'créé'))
        return crees

    def _reinitialiser(self, cible, mot_de_passe):
        if cible.lower() in ('siege', 'siège'):
            compte = CompteAgence.objects.filter(role='siege').first()
        else:
            compte = CompteAgence.objects.filter(code_agence__iexact=cible).first()
        if compte is None:
            raise CommandError(f"Aucun compte pour « {cible} » (lance d'abord creer_comptes).")
        mdp = mot_de_passe or mot_de_passe_aleatoire()
        compte.definir_mot_de_passe(mdp)
        compte.actif = True
        compte.save()
        return (compte.nom, compte.code_agence, mdp, 'mot de passe changé')

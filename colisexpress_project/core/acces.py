# core/acces.py : qui a le droit d'ouvrir quelle page.
#
#   - Le CLIENT (personne de connecté) : seulement la page « suivi de colis ».
#   - Une AGENCE connectée : la page de suivi + le tableau de bord de SON agence.
#   - Le SIÈGE (Colis Express) connecté : tout le site.
#
# Le compte connecté est gardé dans la session : request.session['compte'].

from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache


def compte_courant(request):
    """Le compte connecté (dictionnaire) ou None."""
    return request.session.get('compte')


def est_siege(request):
    c = compte_courant(request)
    return bool(c) and c['role'] == 'siege'


def est_agence(request):
    c = compte_courant(request)
    return bool(c) and c['role'] == 'agence'


def accueil_du_compte(compte):
    """Page d'accueil du compte connecté."""
    return reverse('tableau_bord' if compte['role'] == 'siege' else 'tableau_agence')


def adresse_sure(request, adresse, defaut):
    """Évite qu'on nous renvoie vers un autre site (paramètre « next »)."""
    if adresse and url_has_allowed_host_and_scheme(
            adresse, allowed_hosts={request.get_host()},
            require_https=request.is_secure()):
        return adresse
    return defaut


def _vers_connexion(request):
    return redirect(f"{reverse('connexion')}?next={request.get_full_path()}")


def connexion_requise(vue):
    """Agence OU siège connecté."""
    @wraps(vue)
    @never_cache          # après déconnexion, le bouton « retour » ne montre rien
    def enveloppe(request, *args, **kwargs):
        if not compte_courant(request):
            return _vers_connexion(request)
        return vue(request, *args, **kwargs)
    return enveloppe


def siege_requis(vue):
    """Seulement Colis Express."""
    @wraps(vue)
    @never_cache
    def enveloppe(request, *args, **kwargs):
        c = compte_courant(request)
        if not c:
            return _vers_connexion(request)
        if c['role'] != 'siege':
            messages.error(request, "Cette page est réservée à Colis Express.")
            return redirect(accueil_du_compte(c))
        return vue(request, *args, **kwargs)
    return enveloppe


def agence_requise(vue):
    """Seulement une agence (le siège a son propre tableau de bord)."""
    @wraps(vue)
    @never_cache
    def enveloppe(request, *args, **kwargs):
        c = compte_courant(request)
        if not c:
            return _vers_connexion(request)
        if c['role'] != 'agence':
            return redirect(accueil_du_compte(c))
        return vue(request, *args, **kwargs)
    return enveloppe

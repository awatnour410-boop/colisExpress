"""Événements hors ordre (fiche P11, « Concurrence ») : comparaison de trois ordres.

Pour chaque colis, on reconstitue l'ordre de ses événements de trois façons :
  1. horodatage du terminal (horloge locale, qui peut dériver : SIMULÉ) ;
  2. timeuuid de réception (event_id, horloge du serveur ; un scan transmis en retard arrive tard) ;
  3. horloge de Lamport (src/lamport.py), ordre total (valeur, terminal).
On compare chacun à l'ordre réel, connu seulement du simulateur (colonne rang_reel).
"""
from datetime import datetime

from src.lamport import cle_lamport
from src.requetes import parcourir_colis

METHODES = ("terminal", "timeuuid", "lamport")


def ordres(evts):
    """Renvoie (ordre réel, {méthode: ordre}) sous forme de listes de rangs réels."""
    reel = [e.rang_reel for e in sorted(evts, key=lambda e: e.rang_reel)]
    return reel, {
        "terminal": [e.rang_reel for e in sorted(evts, key=lambda e: (e.horodatage_terminal, e.event_id.time))],
        "timeuuid": [e.rang_reel for e in evts],                     # ordre de regroupement de la table
        "lamport": [e.rang_reel for e in sorted(evts, key=lambda e: cle_lamport(e.lamport, e.terminal_id))],
    }


def inversions(ordre):
    """Nombre de paires consécutives dans le mauvais sens."""
    return sum(1 for a, b in zip(ordre, ordre[1:]) if a > b)


def comparer(max_colis=None, keyspace=None, exemples=3):
    colis = evenements = 0
    faux = dict.fromkeys(METHODES, 0)
    paires = dict.fromkeys(METHODES, 0)
    illustrations = []
    for numero, evts in parcourir_colis(keyspace, max_colis):
        if any(e.rang_reel is None for e in evts):
            continue                                   # colis créé par l'application : pas de vérité
        colis += 1
        evenements += len(evts)
        reel, par_methode = ordres(evts)
        erreurs = {m: o != reel for m, o in par_methode.items()}
        for m, o in par_methode.items():
            faux[m] += erreurs[m]
            paires[m] += inversions(o)
        if (erreurs["terminal"] or erreurs["timeuuid"]) and len(illustrations) < exemples:
            illustrations.append({"numero": numero, "reel": reel, **par_methode})
    return {
        "calcule_le": datetime.now().isoformat(timespec="seconds"),
        "colis": colis, "evenements": evenements,
        "colis_mal_ordonnes": faux,
        "taux_colis_mal_ordonnes_pct": {m: round(100 * faux[m] / colis, 2) if colis else 0 for m in METHODES},
        "paires_inversees": paires,
        "taux_paires_inversees_pct": {m: round(100 * paires[m] / max(evenements - colis, 1), 3)
                                      for m in METHODES},
        "exemples": illustrations,
    }

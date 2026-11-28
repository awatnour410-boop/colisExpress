"""Fonctions communes pour comparer les ordres d'événements d'un colis.
Elles sont utilisées par les tests automatisés (dossier tests)."""
from cassandra.query import SimpleStatement


def verifier(evts):
    """Compare les ordres d'un colis.
    evts = événements dans l'ordre de RÉCEPTION ; chaque événement est
    (lamport, type, agence, heure_terminal, event_id).
    Renvoie (reception_en_desordre, horloge_incoherente)."""
    # 1) L'ordre de réception n'est pas l'ordre logique (Lamport)
    lamports = [e[0] for e in evts]
    recu_desordre = lamports != sorted(lamports)

    # 2) En suivant l'ordre logique, l'heure d'un terminal revient en arrière
    logique = sorted(evts, key=lambda e: e[0])
    heures = [e[3] for e in logique]
    horloge_desordre = any(heures[i] > heures[i + 1] for i in range(len(heures) - 1))

    return recu_desordre, horloge_desordre


def lire_colis(session, limite):
    """Lit les `limite` premiers colis de la table evenements_par_colis.
    Renvoie une liste de (numero_suivi, evts), evts dans l'ordre de réception."""
    requete = SimpleStatement(
        "SELECT numero_suivi, event_id, type_evenement, agence_code, "
        "horodatage_terminal, lamport FROM evenements_par_colis",
        fetch_size=1000,
    )
    colis, courant, evts = [], None, []
    for r in session.execute(requete):
        if r.numero_suivi != courant:            # on change de colis
            if courant is not None:
                colis.append((courant, evts))
                if len(colis) >= limite:
                    return colis
            courant, evts = r.numero_suivi, []
        evts.append((r.lamport, r.type_evenement, r.agence_code,
                     r.horodatage_terminal, r.event_id))
    if courant is not None:
        colis.append((courant, evts))            # dernier colis de la table
    return colis
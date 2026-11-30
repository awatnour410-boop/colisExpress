"""Horloge de Lamport (Lamport, 1978) appliquée aux terminaux de scan.

Chaque terminal garde un compteur local. Le colis joue le rôle du message :
son étiquette porte la valeur de Lamport du dernier scan. Au scan suivant, le terminal
fait  L = max(L_local, L_étiquette) + 1,  écrit L dans l'événement et sur l'étiquette.

Conséquence : le long du trajet d'un colis, les valeurs sont strictement croissantes,
quelles que soient la dérive des horloges des terminaux et l'ordre de réception au serveur.
Les égalités entre colis différents sont départagées par l'identifiant du terminal
(ordre total).
"""


class HorlogeLamport:
    """Compteur de Lamport d'un terminal."""

    def __init__(self, valeur=0):
        self.valeur = valeur

    def evenement_local(self):
        """Événement interne au terminal (aucun message reçu)."""
        self.valeur += 1
        return self.valeur

    def recevoir(self, valeur_recue):
        """Réception d'un message (ici : lecture de l'étiquette du colis)."""
        self.valeur = max(self.valeur, valeur_recue) + 1
        return self.valeur


def scanner(compteurs, terminal_id, etiquette):
    """Scan d'un colis portant `etiquette` par `terminal_id`.

    `compteurs` est le dictionnaire terminal -> valeur (état de toutes les horloges).
    Renvoie la nouvelle valeur, à écrire dans l'événement et sur l'étiquette.
    """
    horloge = HorlogeLamport(compteurs.get(terminal_id, 0))
    valeur = horloge.recevoir(etiquette)
    compteurs[terminal_id] = valeur
    return valeur


def cle_lamport(lamport, terminal_id):
    """Clé de tri de l'ordre total de Lamport : (valeur, terminal)."""
    return (lamport if lamport is not None else 0, terminal_id or "")

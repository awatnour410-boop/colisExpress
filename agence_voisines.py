import sys
import time
from cassandra.cluster import Cluster, NoHostAvailable
from cassandra.query import SimpleStatement
from cassandra.util import datetime_from_uuid1

# ------------------------------------------------------------------
# Nombre de colis à examiner. 0 = tous les colis.
#   python .\evenement_desordres.py     -> 5000 colis (essai rapide)
#   python .\evenement_desordres.py 0   -> tous les colis
# ------------------------------------------------------------------
limite = int(sys.argv[1]) if len(sys.argv) > 1 else 5000


def se_connecter():
    """Se connecte à Cassandra, avec plusieurs essais.
    Cassandra peut mettre 1 à 2 minutes à répondre après un démarrage
    ou après une grosse requête."""
    for essai in range(1, 7):
        cluster = Cluster(
            ["127.0.0.1"], port=9042,
            connect_timeout=30,               # 30 s pour ouvrir la connexion (5 s par défaut)
            control_connection_timeout=30,
        )
        try:
            session = cluster.connect("colisexpress")
            session.default_timeout = 600     # 10 minutes pour chaque requête
            return cluster, session
        except NoHostAvailable:
            cluster.shutdown()
            print(f"Cassandra ne répond pas encore (essai {essai}/6). "
                  f"Nouvelle tentative dans 15 s...", flush=True)
            time.sleep(15)
    print("Impossible de joindre Cassandra. Vérifie avec : docker ps")
    sys.exit(1)


c, s = se_connecter()

# La requête lit la table des événements, par paquets de 1000 lignes.
# Cassandra rend les lignes colis par colis, et pour chaque colis dans
# l'ordre de event_id, c'est-à-dire l'ordre de RÉCEPTION.
requete = SimpleStatement(
    "SELECT numero_suivi, event_id, type_evenement, agence_code, "
    "horodatage_terminal, lamport FROM evenements_par_colis",
    fetch_size=1000,
)


def verifier(evts):
    """Compare les ordres d'un colis.
    evts = liste d'événements dans l'ordre de réception ; chaque événement est
    (lamport, type, agence, heure_terminal, event_id)."""
    # 1) Réception en désordre : l'ordre de réception n'est pas l'ordre logique
    lamports = [e[0] for e in evts]
    recu_desordre = lamports != sorted(lamports)

    # 2) Horloge incohérente : en suivant l'ordre logique (Lamport),
    #    l'heure d'un terminal revient en arrière
    logique = sorted(evts, key=lambda e: e[0])
    heures = [e[3] for e in logique]
    horloge_desordre = any(heures[i] > heures[i + 1] for i in range(len(heures) - 1))

    return recu_desordre, horloge_desordre


# Compteurs et exemples gardés pour l'affichage final
stats = {"total": 0, "recu": 0, "horloge": 0, "un": 0}
exemples = []


def traiter(numero, evts):
    """Vérifie un colis complet et met à jour les compteurs."""
    stats["total"] += 1
    a, b = verifier(evts)
    stats["recu"] += a
    stats["horloge"] += b
    stats["un"] += (a or b)
    if (a or b) and len(exemples) < 3:        # on garde 3 exemples à montrer
        exemples.append((numero, a, b, evts))
    if stats["total"] % 5000 == 0:            # signe de vie
        print(f"  ... {stats['total']} colis examinés", flush=True)


t0 = time.time()
courant, evts = None, []                       # colis en cours de lecture

for r in s.execute(requete):
    if r.numero_suivi != courant:              # on change de colis
        if courant is not None:
            traiter(courant, evts)             # le colis précédent est complet
            if limite and stats["total"] >= limite:
                courant = None                 # limite atteinte : on s'arrête
                break
        courant, evts = r.numero_suivi, []
    evts.append((r.lamport, r.type_evenement, r.agence_code,
                 r.horodatage_terminal, r.event_id))
else:
    if courant is not None:
        traiter(courant, evts)                 # dernier colis de la table

c.shutdown()

# ------------------------- Résultats -------------------------
total = stats["total"]
print(f"\n{total} colis examinés en {time.time() - t0:.1f} s")


def pct(n):
    return f"{100 * n / total:.1f} %" if total else "0 %"


print(f"  Réception en désordre (ordre logique non respecté) : {stats['recu']} colis ({pct(stats['recu'])})")
print(f"  Horloge de terminal incohérente                    : {stats['horloge']} colis ({pct(stats['horloge'])})")
print(f"  Au moins un des deux                               : {stats['un']} colis ({pct(stats['un'])})")

for numero, a, b, evts in exemples:
    print(f"\nExemple {numero} : réception en désordre = {'oui' if a else 'non'}, "
          f"horloge incohérente = {'oui' if b else 'non'}")
    print("  Lamport dans l'ordre de réception :", [e[0] for e in evts])
    print("  Lamport  Type       Agence  Heure du terminal           Heure de réception")
    for e in sorted(evts, key=lambda e: e[0]):      # affichage dans l'ordre logique
        print(f"  {e[0]:>7}  {e[1]:<9}  {e[2]}  {e[3]}  {datetime_from_uuid1(e[4])}")
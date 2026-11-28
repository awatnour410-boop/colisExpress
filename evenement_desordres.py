import sys
import time
from cassandra.cluster import Cluster
from cassandra.query import SimpleStatement
from cassandra.util import datetime_from_uuid1

# Nombre de colis à examiner (0 = tous). Exemple : python .\evenements_desordre.py 0
limite = int(sys.argv[1]) if len(sys.argv) > 1 else 20000

c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")
s.default_timeout = 600

requete = SimpleStatement(
    "SELECT numero_suivi, event_id, type_evenement, agence_code, horodatage_terminal, lamport "
    "FROM evenements_par_colis",
    fetch_size=5000,   # Cassandra envoie les lignes par paquets de 5000
)


def verifier(evts):
    """evts : événements d'un colis, dans l'ordre de réception (event_id).
    Chaque événement = (lamport, type, agence, heure_terminal, event_id)."""
    lamports = [e[0] for e in evts]
    recu_desordre = lamports != sorted(lamports)             # réception pas dans l'ordre logique
    logique = sorted(evts, key=lambda e: e[0])               # ordre logique (Lamport)
    heures = [e[3] for e in logique]
    horloge_desordre = any(heures[i] > heures[i + 1] for i in range(len(heures) - 1))
    return recu_desordre, horloge_desordre


stats = {"total": 0, "recu": 0, "horloge": 0, "un": 0}
exemples = []


def traiter(numero, evts):
    stats["total"] += 1
    a, b = verifier(evts)
    stats["recu"] += a
    stats["horloge"] += b
    stats["un"] += (a or b)
    if (a or b) and len(exemples) < 3:
        exemples.append((numero, a, b, evts))


t0 = time.time()
courant, evts = None, []
for r in s.execute(requete):
    if r.numero_suivi != courant:            # on change de colis
        if courant is not None:
            traiter(courant, evts)
            if limite and stats["total"] >= limite:
                courant = None
                break
        courant, evts = r.numero_suivi, []
    evts.append((r.lamport, r.type_evenement, r.agence_code, r.horodatage_terminal, r.event_id))
else:
    if courant is not None:
        traiter(courant, evts)               # dernier colis de la table
c.shutdown()

total = stats["total"]
print(f"{total} colis examinés en {time.time() - t0:.1f} s")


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
    for e in sorted(evts, key=lambda e: e[0]):
        print(f"  {e[0]:>7}  {e[1]:<9}  {e[2]}  {e[3]}  {datetime_from_uuid1(e[4])}")
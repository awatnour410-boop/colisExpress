import sys
import time
from cassandra.cluster import Cluster

# Le numéro se donne après le nom du fichier. Sans numéro, on prend un exemple.
numero = sys.argv[1] if len(sys.argv) > 1 else "CX-0173191"

c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")
s.default_timeout = 600

# ---- Q6 : statut actuel du colis (une seule ligne) ----
t0 = time.time()
statut = s.execute(
    "SELECT statut, dernier_event_at, dernier_agence, livre "
    "FROM colis_statut WHERE numero_suivi = %s",
    [numero],
).one()
temps_q6 = time.time() - t0

if statut is None:
    print(f"Colis {numero} introuvable.")
else:
    print(f"Colis {numero}")
    print(f"  Statut actuel     : {statut.statut} (agence {statut.dernier_agence})")
    print(f"  Dernier événement : {statut.dernier_event_at}")
    print(f"  Livré             : {'oui' if statut.livre else 'non'}")
    print(f"  [Q6 en {temps_q6:.3f} s]")

    # ---- Q1 : historique du colis (une seule partition, triée par event_id) ----
    t0 = time.time()
    lignes = list(s.execute(
        "SELECT type_evenement, agence_code, horodatage_terminal, lamport "
        "FROM evenements_par_colis WHERE numero_suivi = %s",
        [numero],
    ))
    temps_q1 = time.time() - t0
    print(f"  Historique : {len(lignes)} événements [Q1 en {temps_q1:.3f} s]")
    print("    Lamport  Type       Agence  Heure du terminal")
    for r in lignes:
        print(f"    {r.lamport:>7}  {r.type_evenement:<9}  {r.agence_code}  {r.horodatage_terminal}")

c.shutdown()

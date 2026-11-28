import sys, time
from cassandra.cluster import Cluster
from cassandra.query import SimpleStatement

c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")

t0 = time.time()
total = 0
non_livres = 0
req = SimpleStatement("SELECT numero_suivi, livre FROM colis_statut", fetch_size=5000)
for r in s.execute(req, timeout=600):
    total += 1
    if not r.livre:
        non_livres += 1
print(f"Colis : {total} | jamais livrés : {non_livres} ({time.time() - t0:.0f} s)")

if "--events" in sys.argv:
    t0 = time.time()
    n = 0
    req = SimpleStatement("SELECT numero_suivi FROM evenements_par_colis", fetch_size=5000)
    for _ in s.execute(req, timeout=600):
        n += 1
    print(f"Événements : {n} ({time.time() - t0:.0f} s)")

c.shutdown()
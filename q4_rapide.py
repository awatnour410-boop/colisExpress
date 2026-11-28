import time
from datetime import datetime, timedelta, timezone
from cassandra.cluster import Cluster

seuil = datetime.now(timezone.utc) - timedelta(hours=72)   # plus de 72 h sans scan

c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")

t0 = time.time()
lignes = list(s.execute(
    "SELECT numero_suivi, statut, dernier_agence "
    "FROM colis_non_livres WHERE groupe = 0 AND dernier_event_at < %s",
    [seuil],
))
print(f"Q4 rapide : {len(lignes)} colis en souffrance en {time.time() - t0:.2f} s")
for r in lignes[:5]:
    print(" ", r.numero_suivi, r.statut, r.dernier_agence)

c.shutdown()
import time
from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.query import SimpleStatement

c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")
s.default_timeout = 600 
s.execute(
    "CREATE TABLE IF NOT EXISTS colis_non_livres ("
    "groupe int, dernier_event_at timestamp, numero_suivi text, statut text, dernier_agence text, "
    "PRIMARY KEY ((groupe), dernier_event_at, numero_suivi))"
)
s.execute("TRUNCATE colis_non_livres", timeout=120)
ins = s.prepare(
    "INSERT INTO colis_non_livres (groupe, dernier_event_at, numero_suivi, statut, dernier_agence) "
    "VALUES (0, ?, ?, ?, ?)"
)

t0 = time.time()
lignes = []
total = 0
req = SimpleStatement(
    "SELECT numero_suivi, statut, dernier_event_at, dernier_agence, livre FROM colis_statut",
    fetch_size=5000,
)
for r in s.execute(req, timeout=600):
    total += 1
    if not r.livre:
        lignes.append((r.dernier_event_at, r.numero_suivi, r.statut, r.dernier_agence))
execute_concurrent_with_args(s, ins, lignes, concurrency=32)
print(f"{total} colis lus, {len(lignes)} copiés dans colis_non_livres en {time.time() - t0:.0f} s")
c.shutdown()
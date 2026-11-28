from cassandra.cluster import Cluster
from neo4j import GraphDatabase

c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")
rows = s.execute(
    "SELECT type_evenement, agence_code, lamport FROM evenements_par_colis WHERE numero_suivi = %s",
    ["TEST-0001"],
)
print("Cassandra :", [(r.type_evenement, r.agence_code, r.lamport) for r in rows])
c.shutdown()

d = GraphDatabase.driver("bolt://127.0.0.1:7687", auth=("neo4j", "password123"))
with d.session() as ses:
    n = ses.run("MATCH (a:Agence) RETURN count(a) AS n").single()["n"]
print("Neo4j : agences =", n)
d.close()
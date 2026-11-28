import time
from collections import Counter
from cassandra.cluster import Cluster
from neo4j import GraphDatabase

# Un hub est "saturé" si sa charge dépasse FACTEUR x la moyenne des hubs.
# Valeur PROVISOIRE : le cahier des charges ne fixe pas de seuil.
FACTEUR = 2

t0 = time.time()

# ---- ÉTAPE 1 : compter les colis non livrés par agence (dans Cassandra) ----
c = Cluster(["127.0.0.1"], port=9042)
s = c.connect("colisexpress")
s.default_timeout = 600          # on laisse 10 minutes à Cassandra pour répondre
charge = Counter()               # le "carnet" : agence -> nombre de colis
for r in s.execute("SELECT dernier_agence FROM colis_non_livres WHERE groupe = 0"):
    charge[r.dernier_agence] += 1    # un trait de plus pour l'agence du dernier scan
c.shutdown()

# ---- ÉTAPE 2 : trouver les agences de transit = les hubs (dans Neo4j) ----
d = GraphDatabase.driver("bolt://127.0.0.1:7687", auth=("neo4j", "password123"))
with d.session() as ses:
    res = ses.run(
        "MATCH (a:Agence {hub: true}) "
        "OPTIONAL MATCH (a)-[:LIAISON {type: 'corridor'}]-(b:Agence) "
        "RETURN a.code AS code, a.region AS region, count(DISTINCT b) AS corridors"
    )
    transit = {r["code"]: (r["region"], r["corridors"]) for r in res}
d.close()

# ---- ÉTAPE 3 : classer les hubs et repérer les saturés ----
total = sum(charge.values())
dans_transit = sum(charge[code] for code in transit)
moyenne = dans_transit / len(transit)
seuil = FACTEUR * moyenne
classement = sorted(transit, key=lambda code: charge[code], reverse=True)

print(f"{len(transit)} agences de transit, {total} colis non livrés au total "
      f"({dans_transit} dans les agences de transit)")
print(f"Moyenne : {moyenne:.0f} colis, seuil de saturation : {seuil:.0f}, "
      f"calculé en {time.time() - t0:.2f} s")
print("Rang  Agence   Région         Corridors  Colis non livrés")
for i, code in enumerate(classement, 1):
    region, corridors = transit[code]
    marque = "  SATUREE" if charge[code] > seuil else ""
    print(f"{i:>4}  {code}   {region:<13}  {corridors:>9}  {charge[code]:>16}{marque}")
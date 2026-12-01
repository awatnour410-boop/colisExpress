# Mesures avant / après index (E8)

Mesuré le 20261201_0846, keyspace `colisexpress`, agence AG-001. Traces brutes : `index_traces_20261201_0846.txt`.

## Cassandra (TRACING ON, cohérence ONE)

| Requête | Résultat | Durée client (s) | Durée coordinateur (ms) | Lignes | Pages | Événements de trace | Nœuds |
|---|---|---|---|---|---|---|---|
| a) sans index (ALLOW FILTERING, pages de 100) | ok | 29.838 | 28546.4 | 1867 | 19 | 413 | 3 |
| b) avec index SAI (livre, dernier_agence), pages de 100 | ok | 24.562 | 7737.4 | 1867 | 19 | 6477 | 3 |
| c) table dédiée colis_non_livres (une partition) | ok | 0.169 | 76.8 | 1867 | 1 | 11 | 1 |

## Neo4j (PROFILE)

| Requête | Lignes | db hits | Opérateurs | Durée (ms) |
|---|---|---|---|---|
| sans index (contrainte supprimée) | 6 | 120 | ProduceResults@neo4j → Projection@neo4j → Filter@neo4j → Expand(All)@neo4j → Filter@neo4j → NodeByLabelScan@neo4j | 410 |
| avec index (contrainte d'unicité) | 6 | 21 | ProduceResults@neo4j → Projection@neo4j → Filter@neo4j → Expand(All)@neo4j → NodeUniqueIndexSeek@neo4j | 374 |

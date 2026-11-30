CALL gds.graph.project('reseau','Agence',{LIAISON:{properties:'duree_h',orientation:'UNDIRECTED'}});
MATCH (s:Agence {code:'AG-039'}), (t:Agence {code:'AG-008'})
CALL gds.shortestPath.dijkstra.stream('reseau',{sourceNode:s,targetNode:t,relationshipWeightProperty:'duree_h'})
YIELD totalCost, nodeIds
RETURN totalCost, [n IN gds.util.asNodes(nodeIds) | n.code] AS chemin;
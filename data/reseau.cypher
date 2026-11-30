CREATE CONSTRAINT agence_code IF NOT EXISTS FOR (a:Agence) REQUIRE a.code IS UNIQUE;

UNWIND [
  ['Centre',1,7], ['Littoral',8,7], ['Ouest',15,5], ['Nord-Ouest',20,5], ['Sud-Ouest',25,4],
  ['Sud',29,3], ['Est',32,3], ['Adamaoua',35,4], ['Nord',39,5], ['Extreme-Nord',44,7]
] AS reg
UNWIND range(reg[1], reg[1] + reg[2] - 1) AS n
MERGE (a:Agence {code: 'AG-' + right('00' + toString(n), 3)})
SET a.region = reg[0], a.rang = n - reg[1], a.taille = reg[2],
    a.hub = (n = reg[1]),
    a.nom = 'Agence ' + reg[0] + ' ' + toString(n - reg[1] + 1),
    a.active = true;

MATCH (h:Agence {hub: true}), (a:Agence)
WHERE a.region = h.region AND a.hub = false
MERGE (h)-[l:LIAISON]->(a)
SET l.type = 'region', l.duree_h = 1.0 + (a.rang % 3) * 0.5,
    l.distance_km = (1.0 + (a.rang % 3) * 0.5) * 60;

MATCH (a:Agence), (b:Agence)
WHERE a.region = b.region AND a.rang >= 1 AND b.rang = a.rang + 1
MERGE (a)-[l:LIAISON]->(b)
SET l.type = 'region', l.duree_h = 1.0, l.distance_km = 60.0;

MATCH (a:Agence), (b:Agence)
WHERE a.region = b.region AND a.taille >= 4 AND a.rang = a.taille - 1 AND b.rang = 1
MERGE (a)-[l:LIAISON]->(b)
SET l.type = 'region', l.duree_h = 1.0, l.distance_km = 60.0;

UNWIND [
  ['Centre','Littoral',4.0], ['Centre','Ouest',5.0], ['Centre','Sud',3.0], ['Centre','Est',7.0],
  ['Centre','Adamaoua',10.0], ['Littoral','Ouest',4.0], ['Littoral','Sud-Ouest',2.5],
  ['Littoral','Sud',4.0], ['Ouest','Nord-Ouest',2.5], ['Sud-Ouest','Nord-Ouest',5.0],
  ['Ouest','Adamaoua',9.0], ['Adamaoua','Nord',5.0], ['Adamaoua','Est',8.0],
  ['Nord','Extreme-Nord',3.5]
] AS c
MATCH (a:Agence {region: c[0], hub: true}), (b:Agence {region: c[1], hub: true})
MERGE (a)-[l:LIAISON]->(b)
SET l.type = 'corridor', l.duree_h = c[2], l.distance_km = c[2] * 60;
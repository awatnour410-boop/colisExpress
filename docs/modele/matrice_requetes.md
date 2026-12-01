# Matrice requête → table (ColisExpress, P11)

Méthode : on liste d'abord les accès (requêtes), puis on crée une table par accès dans Cassandra
(chapitre 3, §3.7 ; Chebotko et al., 2015). Les attributs cherchés par égalité forment la clé de
partition ; ceux cherchés par plage ou servant au tri deviennent des colonnes de regroupement.

| Requête | Accès (égalité / plage) | Table ou base | Clé de partition | Regroupement | Partitions lues |
|---|---|---|---|---|---|
| Q1 historique d'un colis | numéro = ? | `evenements_par_colis` | `numero_suivi` | `event_id` | 1 |
| Q2 colis arrivés dans une agence un jour donné | agence = ?, jour = ?, type = ARRIVEE | `evenements_par_agence_jour` | `(agence_code, jour)` | `type_evenement`, `event_id` | 1 |
| Q3 itinéraire entre deux agences | départ, arrivée | Neo4j `:Agence`, `:LIAISON` | — | — | parcours de graphe |
| Q4 colis en souffrance (> 72 h) | pour chaque agence : dernier scan < référence − 72 h | `colis_non_livres` | `agence_code` | `dernier_event_at` (plage), `numero_suivi` | 1 par agence (50) |
| Q5 hubs saturés un jour donné | hub = ?, jour = ?, type ∈ {TRANSIT, TRI} | Neo4j (hubs) + `evenements_par_agence_jour` | `(agence_code, jour)` | `type_evenement` | 1 par hub (10) |
| Q6 suivi public | numéro = ? | `colis_statut` | `numero_suivi` | — | 1 |
| Q7 colis déposés dans une agence un jour donné | agence = ?, jour = ?, type = DEPOT | `evenements_par_agence_jour` | `(agence_code, jour)` | `type_evenement` | 1 |
| Q8 agences voisines | code = ? | Neo4j | — | — | voisinage direct |
| Q9 activité d'une agence sur N jours | agence = ?, jour ∈ [J−N+1, J] | `evenements_par_agence_jour` | `(agence_code, jour)` | — | N |
| A1 délai par liaison | tous les colis | `evenements_par_colis` + Neo4j | — | — | parcours complet |
| A2 livraison < 48 h | tous les colis | `colis_statut` | — | — | parcours complet |
| A3 centralité | toutes les paires d'agences | Neo4j (APOC) | — | — | 1 225 plus courts chemins |
| A4 saturation sur une période | hub, jour | `evenements_par_agence_jour` | `(agence_code, jour)` | `type_evenement` | 10 × nb de jours |
| Ordres hors séquence | tous les colis | `evenements_par_colis` | — | — | parcours complet |

## Écritures (dénormalisation)

Un scan écrit dans :
1. `evenements_par_colis` (historique) ;
2. `evenements_par_agence_jour` (vue par agence et par jour) ;
3. `colis_statut` (état courant et étiquette de Lamport, par LWT dans l'application) ;
4. `colis_non_livres` : suppression de l'ancienne ligne et insertion de la nouvelle, sauf à la livraison.

Plan de mise à jour des copies : l'application écrit 1, 2 et 4 dans un **lot journalisé** (tout ou rien),
après la LWT sur 3. Le générateur écrit par **lots non journalisés d'une seule partition** (chargement en masse).

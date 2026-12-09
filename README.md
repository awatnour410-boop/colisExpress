# ColisExpress — suivi de colis interurbain (IFT533, sujet P11)

Un transporteur fictif achemine des colis entre **50 agences**. Chaque scan (dépôt, transit, tri, arrivée,
livraison) produit un événement envoyé par un terminal dont l'horloge peut dériver.
Le projet combine deux familles de bases NoSQL :

- **Cassandra** (orientée colonnes, base principale) : les événements de suivi, en écriture massive,
  sur un **cluster de 3 nœuds, facteur de réplication 3** ;
- **Neo4j** (graphe, base secondaire) : le réseau des agences et des liaisons, les itinéraires
  (Dijkstra pondéré) et la centralité.

Toutes les données sont **fictives et simulées** (trajets, durées, distances, dérives d'horloge, retards).

## Auteurs

| Membre | Compte GitHub |
|---|---|
| [NOM PRÉNOM — MEMBRE 1] | [awatnour410-boop](https://github.com/awatnour410-boop) |
| [NOM PRÉNOM — MEMBRE 2] | [Mkdf73](https://github.com/Mkdf73) |
| [NOM PRÉNOM — MEMBRE 3] | [COMPTE GITHUB — MEMBRE 3] |

Projet réalisé en **trinôme** : l'extension « pour aller plus loin » (réacheminement automatique) est traitée.

Cours IFT533 – Bases de données non structurées (NoSQL), IUT de Ngaoundéré, 2026-2027.
Licence MIT (voir `LICENSE`).

## Prérequis

- Git et Docker (Engine 24 ou plus récent, avec Compose v2). Rien d'autre à installer.
- Environ 6 Go de RAM libres pour les conteneurs (3 nœuds Cassandra à 512 Mo de heap, Neo4j, application).
- Ports libres : 8000 (web), 7474 et 7687 (Neo4j). Ils se changent dans `.env` (`APP_PORT`, `NEO4J_HTTP_PORT`, `NEO4J_BOLT_PORT`).
- Images utilisées : `cassandra:5.0`, `neo4j:5` (APOC inclus), `python:3.12-slim`.
- Sous Linux, si votre identifiant n'est pas 1000 (`id -u`), décommentez `UID_HOTE` et `GID_HOTE` dans `.env` :
  les conteneurs écrivent dans `data/reprise/` et `docs/rapport/resultats/`.

## Installation et démonstration (5 commandes)

```bash
git clone https://github.com/awatnour410-boop/colisExpress.git
cd colisExpress
cp .env.example .env            # ou ./scripts/generer_env.sh pour des mots de passe aléatoires
docker compose up -d
./scripts/demo.sh
```

`docker compose up -d` démarre les 3 nœuds Cassandra l'un après l'autre, puis Neo4j. Le service `init`
(idempotent, voir `scripts/init.py`) :

1. active l'authentification (administrateur lu dans `.env`, compte par défaut `cassandra` désactivé) ;
2. crée le keyspace en `NetworkTopologyStrategy` RF = 3 et les tables (`scripts/schema.cql`) ;
3. charge le réseau des 50 agences dans Neo4j (`data/reseau.cypher`) ;
4. génère un jeu de démonstration de **5 000 colis** (graine 42).

Comptez 5 à 10 minutes au premier démarrage sur un portable. Ensuite, `scripts/demo.sh` rejoue toutes les
requêtes en moins de 5 minutes. L'interface web est sur http://localhost:8000.

### Volume complet de la fiche (500 000 colis, ≈ 3 millions d'événements)

```bash
./scripts/seed.sh 500000                                          # premier plan
setsid nohup ./scripts/seed.sh 500000 > data/reprise/seed.log 2>&1 &   # ou en tâche détachée
```

Le générateur (`data/generateur.py`) est **reproductible** (graine fixe, identifiants déterministes) et
**reprenable** : il écrit par tranches de 10 000 colis et garde un point de reprise dans `data/reprise/`.
Relancer la même commande après une coupure reprend à la dernière tranche confirmée, sans doublon.
Mesuré sur notre portable (i5-8265U, 3 nœuds RF = 3) : 500 000 colis et 2 972 870 événements en 2 h 10 min
(63,8 colis/s). Bilan : `docs/rapport/resultats/generation_colisexpress_500000.json`.

## Architecture

![Architecture](docs/modele/architecture.svg)

| Service | Image | Rôle |
|---|---|---|
| `cassandra1..3` | `cassandra:5.0` | cluster de 3 nœuds, dc1, RF = 3, authentification et autorisations |
| `neo4j` | `neo4j:5` | réseau des agences, Dijkstra et centralité avec APOC (pas de GDS : non inclus dans l'image) |
| `init` | image du projet | rôles, schéma, réseau, jeu de démonstration (s'arrête une fois fini) |
| `app` | image du projet (`python:3.12-slim`) | interface web Django (port 8000) et CLI `python -m src.cli` |

```
data/        générateur (generateur.py) et réseau Neo4j (reseau.cypher)
src/         bases.py (connexions, niveaux de cohérence), requetes.py (Q1–Q9, A1–A4), scans.py (écritures, LWT),
             lamport.py, ordre.py, reacheminement.py, cli.py ; web/ : application Django
scripts/     init.py, schema.cql, seed.sh, bench.py, panne.sh, charge_panne.py, demo.sh, generer_env.sh
tests/       tests unitaires et d'intégration (pytest)
docs/        modele/ (schémas), rapport/ (rapport.pdf, sources, resultats/), presentation/
```

## Choix des bases (résumé)

| Besoin | Base | Pourquoi |
|---|---|---|
| ~3 M d'événements en ajout seul, lus par colis ou par agence et par jour | Cassandra | écritures massives réparties, une table par requête, pas de jointure à l'exécution, disponibilité pendant une panne (niveau de cohérence réglable par requête) |
| Réseau d'agences, plus court chemin pondéré, centralité | Neo4j | parcours de graphe natif (Dijkstra, chemins), modèle proche du métier |

Une base relationnelle ferait **mieux** pour les contraintes d'intégrité (clé étrangère agence ↔ événement),
les transactions multi-tables et les requêtes ad hoc (SQL, jointures). Elle ferait **moins bien** pour
l'écriture répartie et continue de millions d'événements sur plusieurs nœuds sans point unique de défaillance,
et pour les parcours de graphe (requêtes récursives coûteuses). Détails : rapport, partie 4.

## Modèle de données

Schémas : `docs/modele/cassandra.svg`, `docs/modele/neo4j.svg`, matrice requête → table : `docs/modele/matrice_requetes.md`.

| Table Cassandra | Clé de partition | Regroupement | Requêtes |
|---|---|---|---|
| `evenements_par_colis` | `numero_suivi` | `event_id` (timeuuid de réception) | Q1, A1, ordres |
| `evenements_par_agence_jour` | `(agence_code, jour)` | `type_evenement`, `event_id` | Q2, Q5, Q7, Q9, A4 |
| `colis_statut` | `numero_suivi` | — | Q6 (suivi public), A2, LWT de Lamport |
| `colis_non_livres` | `agence_code` | `dernier_event_at`, `numero_suivi` | Q4, indicateur de Q5 |

Neo4j : `(:Agence {code, nom, region, hub, active})-[:LIAISON {duree_h, distance_km, type}]->(:Agence)`,
10 hubs régionaux, 92 liaisons dont 14 corridors entre hubs (durées **simulées**).

## Requêtes métier et traitements (CLI)

Dans le conteneur de l'application : `docker compose exec app python -m src.cli <commande>`
(options : `--json`, `--sortie fichier.json`, `--keyspace`, `--max N`).

| N° | Requête | Commande | Base / table |
|---|---|---|---|
| Q1 | Historique d'un colis (ordre de réception et ordre de Lamport) | `q1 CX-0000001` | Cassandra `evenements_par_colis` |
| Q2 | Colis arrivés dans une agence un jour donné | `q2 AG-013 2026-10-01` | Cassandra `evenements_par_agence_jour` |
| Q3 | Itinéraire le plus court pondéré entre deux agences | `q3 AG-039 AG-008` | Neo4j (`apoc.algo.dijkstra`) |
| Q4 | Colis en souffrance (aucun scan depuis plus de 72 h) | `q4 [--seuil 72]` | Cassandra `colis_non_livres` |
| Q5 | Agences de transit saturées un jour donné | `q5 2026-10-20` | Neo4j (hubs) + Cassandra `evenements_par_agence_jour` |
| Q6 | Suivi public : état courant d'un colis | `q6 CX-0000001` | Cassandra `colis_statut` |
| Q7 | Colis déposés dans une agence un jour donné | `q7 AG-024 2026-10-01` | Cassandra `evenements_par_agence_jour` |
| Q8 | Agences voisines d'une agence | `q8 AG-001` | Neo4j |
| Q9 | Activité d'une agence jour par jour | `q9 AG-001 2026-10-20 --jours 7` | Cassandra `evenements_par_agence_jour` |
| A1 | Délai moyen et médian par liaison (map-reduce) | `a1 [--max-colis N]` | Cassandra + Neo4j |
| A2 | Taux de livraison en moins de 48 h, sur tous les colis | `a2` | Cassandra `colis_statut` |
| A3 | Agences les plus centrales (intermédiarité, degré, proximité) | `a3` | Neo4j (Cypher + APOC) |
| A4 | Jours de saturation des hubs sur une période | `a4 2026-10-01 2026-11-09` | Cassandra + Neo4j |
| — | Comparaison des ordres : horodatage du terminal, timeuuid, Lamport | `ordre [--max-colis N]` | Cassandra |
| X1 | Coupure d'une liaison et réacheminement automatique des colis en route | `couper AG-035 AG-015 [--simulation]` | Neo4j + Cassandra `colis_non_livres`, `colis_statut`, `reacheminements` |
| X2 | Rétablir une liaison / lister les liaisons coupées | `retablir AG-035 AG-015`, `coupees` | Neo4j |

**Q4** compte 72 h avant la **date de référence** des données (fin de la simulation, 10/11/2026 00:00,
table `meta`), et non avant l'heure du jour. **Q5** : un hub est saturé un jour J si son flux de transit
(scans `TRANSIT` + `TRI`) dépasse 1,5 fois la moyenne des hubs ce jour-là (goulot d'étranglement).

### Pour aller plus loin (trinôme) : réacheminement quand une liaison est coupée

`src/reacheminement.py`. Une liaison coupée change de type dans Neo4j (`LIAISON` → `LIAISON_COUPEE`,
`apoc.refactor.setType`, propriétés conservées) : Dijkstra, qui ne suit que `LIAISON`, l'évite sans autre
changement. Les colis non livrés dont l'itinéraire restant (agence du dernier scan → destination) passait par
cette liaison reçoivent un nouvel itinéraire, journalisé dans la table `reacheminements` (une partition par
coupure). Mesure sur le volume complet (`docs/rapport/resultats/reacheminement_AG-035_AG-015.json`) :
coupure AG-035–AG-015, 13 856 colis en route examinés, 3 464 réacheminés, aucun sans chemin,
surcoût moyen 3,91 h (durées simulées), 41 s. Test : `test_reacheminement_quand_une_liaison_est_coupee`.

## Cohérence, concurrence et horloges

Niveaux de cohérence choisis **donnée par donnée** (`src/bases.py`, chapitre 5 du cours) :

| Donnée | Niveau | Raison |
|---|---|---|
| Événements de scan (écriture) | ONE | ajout seul, aucun conflit ; un scan ne doit jamais être refusé pendant une panne (AP) |
| Suivi public (lecture) | ONE | aucune décision irréversible ; cohérence à terme acceptable |
| État du colis, étiquette de Lamport | QUORUM + LWT (SERIAL) | écritures concurrentes possibles : mise à jour conditionnelle |
| Traitements analytiques | ONE | lectures massives, résultats statistiques |

- **Horloge de Lamport** (`src/lamport.py`) : un compteur par terminal ; le colis porte sur son étiquette la
  valeur du dernier scan ; chaque scan fait `max(local, étiquette) + 1`.
- **Événements hors ordre** : `python -m src.cli ordre` compare l'ordre par horodatage du terminal (dérive
  simulée : ±5 min en général, 1 à 6 h pour 10 % de terminaux défaillants), par timeuuid de réception
  (5 % des scans transmis en retard) et par Lamport, avec l'ordre réel connu du simulateur.
- **Course sur un scan** : `tests/test_integration.py::test_course_sur_le_scan_d_un_colis` lance 6 scans
  simultanés du même colis. Sans LWT, des étiquettes sont perdues (test en échec attendu, `xfail`) ; avec la LWT
  `UPDATE … IF lamport = ?`, le même test passe.

## Expériences et mesures

```bash
./scripts/panne.sh                                    # E4 : arrêt d'un nœud pendant la charge, ONE/QUORUM/ALL, repair
./scripts/demo_panne.sh                               # version courte pour la soutenance (≈ 2 min, pause entre les étapes)
docker compose exec app python scripts/bench.py       # E8 : TRACING (Cassandra) et PROFILE (Neo4j), avant/après index
```

Les sorties brutes (CSV, JSON, traces) et leurs résumés en Markdown sont dans `docs/rapport/resultats/`.

## Tests

```bash
docker compose exec app python -m pytest                       # unitaires + intégration (vrai cluster)
docker compose exec -w /app/src/web app python manage.py test core --settings=colisexpress_project.settings_test
```

## Interface web

- http://localhost:8000 : **suivi public** d'un colis, sans connexion (F3).
- Espace du siège : nom « Colis Express », mot de passe `DJANGO_SIEGE_PASSWORD` de votre `.env`.
- Comptes des agences : mots de passe aléatoires écrits seulement dans `data/reprise/comptes_agences.csv`
  (jamais affichés, jamais versionnés).

## Sécurité

- Aucun secret dans le dépôt : tout est dans `.env` (non versionné) ; `.env.example` donne le modèle.
- Cassandra : `PasswordAuthenticator` et `CassandraAuthorizer` ; l'application utilise un rôle limité à
  `SELECT` et `MODIFY` sur son keyspace.
- L'ancien mot de passe Neo4j écrit en clair dans les premières versions du dépôt n'est plus utilisé.

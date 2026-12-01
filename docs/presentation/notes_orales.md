# Notes orales — soutenance ColisExpress (P11)

Format de la plateforme : **10 min d'exposé**, 5 min de démonstration en direct, 10 min de questions individuelles.
Texte de l'exposé : 1387 mots, soit environ 10.7 min à 130 mots par minute. Partage : orateur 1 = diapositives 1 à 5, 13, 14 ; orateur 2 = diapositives 6 à 12.

## Exposé (10 minutes)

### 1. ColisExpress — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 0:00 → 0:25 (25 s)

Bonjour. Nous présentons ColisExpress, le sujet P11 : le suivi de colis d'un transporteur fictif, construit avec deux bases NoSQL, Cassandra et Neo4j. Je présente le contexte, les requêtes et le modèle Cassandra ; mon binôme présente le réseau, l'architecture, la panne et la concurrence, puis je conclus. Toutes les données sont fictives et générées par un script ; le dépôt est public et se lance en cinq commandes.

### 2. 50 agences, 3 millions de scans, des horloges qui dérivent — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 0:25 → 1:10 (45 s)

Le transporteur relie 50 agences. Chaque passage d'un colis devant un terminal produit un événement. La fiche demande 500 000 colis et 3 millions d'événements. Deux difficultés rendent le sujet intéressant : un terminal hors ligne envoie ses scans en retard, et son horloge peut dériver. L'ordre d'arrivée au serveur n'est donc pas l'ordre réel. Il faut pourtant donner un historique fiable au client, repérer les colis bloqués et rester disponible quand un serveur tombe. Le système doit donc écrire beaucoup, rester disponible quand un serveur tombe, et savoir reconstituer l'ordre réel des événements même quand les horloges mentent.

### 3. Neuf requêtes pilotent le modèle — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 1:10 → 1:55 (45 s)

Nous avons commencé par les requêtes, comme le demande le chapitre 3. La fiche en impose cinq ; nous en avons neuf, plus quatre traitements analytiques. Elles ont les mêmes numéros dans le README, la ligne de commande et le rapport. Deux définitions ont été fixées par nous : un colis est en souffrance s'il n'a pas été scanné depuis 72 heures à la date de référence des données ; un hub est saturé si son flux dépasse 1,5 fois la moyenne des hubs. Le type d'accès, égalité ou plage, a décidé des clés de chaque table. Une requête qui n'est pas dans cette liste demanderait une nouvelle table : c'est le prix du modèle guidé par les requêtes.

### 4. Deux formes de données, deux bases — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 1:55 → 2:40 (45 s)

Les événements sont nombreux, jamais modifiés, lus par colis ou par agence et par jour : c'est le profil de Cassandra. Le réseau est petit mais interrogé par parcours : c'est le profil de Neo4j. Une base relationnelle ferait mieux pour l'intégrité, les transactions et les requêtes libres. Elle ferait moins bien pour écrire des millions d'événements sur plusieurs serveurs, pour continuer à écrire quand le serveur principal tombe, et pour les chemins dans un graphe. C'est la persistance polyglotte décrite par Sadalage et Fowler : une base adaptée à chaque forme de données, au prix d'une cohérence à gérer nous-mêmes entre les deux bases, par le code d'agence.

### 5. Une table Cassandra par requête — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 2:40 → 3:25 (45 s)

Chaque requête a sa table. Pour Q2, la clé de partition est le couple agence et jour : le jour borne la taille de la partition, comme le mois dans l'exemple du cours. Pour Q4, la première version mettait tous les colis non livrés dans une seule partition ; nous l'avons partitionnée par agence. Un scan est écrit dans trois ou quatre tables : c'est la dénormalisation, avec un plan de mise à jour, un lot journalisé dans l'application. Nous avons aussi mesuré qu'une partition agence-jour reste petite, et que chaque requête de la liste ne lit qu'une partition, sauf Q4 qui en lit une par agence, en parallèle.

### 6. Le réseau dans Neo4j : chemins et centralité — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 3:25 → 4:05 (40 s)

Le réseau est un graphe d'agences reliées par des liaisons pondérées par la durée. L'itinéraire Q3 est calculé dans Neo4j par la procédure Dijkstra d'APOC, incluse dans l'image. La centralité compte, pour chaque agence, les plus courts chemins qui la traversent : [À MESURER : a3_top] arrive en tête. Une séquence garantit qu'un code d'agence supprimé n'est jamais réattribué, sinon une nouvelle agence hériterait de l'historique de l'ancienne. Neo4j Community ne se distribue pas ; c'est pourquoi l'exigence de trois nœuds porte sur Cassandra, comme le prévoit le sujet pour les projets à dominante colonnes.

### 7. Trois nœuds, RF = 3, cinq commandes — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 4:05 → 4:45 (40 s)

Docker Compose démarre trois nœuds Cassandra, l'un après l'autre, puis Neo4j. Chaque partition existe sur les trois nœuds. L'authentification est activée, le compte par défaut est désactivé et tous les secrets sont dans le fichier .env, qui n'est pas versionné. Le service init crée les rôles, le schéma et le réseau. Du clonage à la démonstration, il faut cinq commandes. Les vérifications de santé testent simplement l'ouverture des ports : nos premières vérifications lançaient une machine Java à chaque test et saturaient le portable.

### 8. [À MESURER : gen_colis] colis, [À MESURER : gen_evenements] événements — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 4:45 → 5:25 (40 s)

Le générateur est reproductible : tout le hasard d'un colis vient de la graine, y compris les identifiants des événements. Il écrit par tranches de dix mille colis et garde un point de reprise. C'est utile : la machine s'est éteinte pendant notre nuit de travail, et la génération repart toujours de la dernière tranche confirmée. Le volume complet a pris [À MESURER : gen_duree] sur notre portable. Les lots non journalisés ne regroupent que des lignes d'une même partition : ils n'ajoutent aucune coordination entre nœuds, ce qui rend le chargement plusieurs fois plus rapide.

### 9. Un nœud tombe pendant la charge — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 5:25 → 6:15 (50 s)

Expérience de panne : trois clients écrivent et lisent en continu, en ONE, QUORUM et ALL. Après [À MESURER : panne_t1] secondes, nous tuons le troisième nœud. Pendant la panne, ONE réussit [À MESURER : taux_p2_ONE_e] % des écritures, QUORUM [À MESURER : taux_p2_QUORUM_e] %, ALL [À MESURER : taux_p2_ALL_e] %. Nous redémarrons le nœud, lançons nodetool repair, puis relisons en ALL chaque écriture confirmée : [À MESURER : panne_perdues] perdue. Les écritures confirmées pendant la panne ont été gardées par les autres nœuds sous forme de hints, puis rejouées ; le repair a ensuite comparé et resynchronisé les trois copies.

### 10. Le niveau de cohérence est un curseur — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 6:15 → 7:00 (45 s)

Le théorème CAP dit qu'en cas de partition il faut choisir entre cohérence et disponibilité. Avec ALL, le cluster refuse : il choisit la cohérence. Avec QUORUM, deux nœuds sur trois suffisent : il reste disponible et, si on lit et écrit en QUORUM, R plus W vaut 4, plus que N égal 3 : on lit toujours la dernière écriture. PACELC ajoute qu'en l'absence de panne, on paie la cohérence en latence. Nous avons donc choisi le niveau donnée par donnée. Pour nos données, les scans sont en ONE car on ne doit jamais refuser un scan, et l'étiquette de Lamport passe par une transaction légère, car deux scans simultanés sont dangereux.

### 11. Remettre les événements dans l'ordre — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 7:00 → 7:50 (50 s)

Trois façons d'ordonner l'historique. L'heure du terminal se trompe pour [À MESURER : ordre_terminal_pct] % des colis, à cause des horloges qui dérivent. Le timeuuid, l'heure de réception au serveur, se trompe pour [À MESURER : ordre_timeuuid_pct] %, à cause des scans envoyés en retard. L'horloge de Lamport ne se trompe jamais : chaque terminal garde un compteur, l'étiquette du colis porte la dernière valeur, et chaque scan prend le maximum des deux plus un. Lamport donne l'ordre causal, pas l'heure : pour mesurer des durées, comme le délai par liaison, nous utilisons l'heure de réception au serveur et la médiane.

### 12. Deux scans simultanés : la LWT corrige — Orateur 2 : [NOM PRÉNOM] (Mkdf73) — 7:50 → 8:35 (45 s)

Deux postes peuvent scanner le même colis au même instant. Chacun lit l'étiquette et écrit la valeur suivante : les deux écrivent la même, une mise à jour est perdue. Notre test lance six scans simultanés. Sans protection, il échoue, c'est la démonstration du problème. Avec une transaction légère, une mise à jour conditionnelle IF lamport égal la valeur lue, un seul scan gagne à chaque tour, les autres relisent, et le même test passe. Sous forte charge, une transaction légère peut répondre que son résultat est inconnu ; nous relisons alors en SERIAL pour savoir si notre mise à jour a été retenue avant de la rejouer.

### 13. Analyses et index mesurés — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 8:35 → 9:20 (45 s)

Les traitements analytiques tournent sur le jeu complet : [À MESURER : a2_taux_livres] % des colis livrés l'ont été en moins de 48 heures. Pour les index, la même question, les colis non livrés d'une agence, prend [À MESURER : idx_c0_s] secondes avec ALLOW FILTERING, qui parcourt tout le cluster, [À MESURER : idx_c1_s] avec un index SAI, et [À MESURER : idx_c2_s] avec notre table dédiée, qui ne lit qu'une partition. Dans Neo4j, l'index sur le code d'agence fait passer de [À MESURER : idx_n0_hits] à [À MESURER : idx_n1_hits] accès. La centralité est calculée sans GDS, avec APOC, sur les 1 225 paires d'agences. Les hubs les plus centraux sont aussi ceux qui saturent le plus souvent.

### 14. Limites et ce que nous retenons — Orateur 1 : [NOM PRÉNOM DU BINÔME] (awatnour410-boop) — 9:20 → 9:55 (35 s)

Nos limites : trois nœuds sur un seul ordinateur, des données simulées et un Neo4j non distribué. Nous retenons trois idées : le modèle découle des requêtes, la cohérence se règle donnée par donnée, et l'ordre de causalité demande une horloge logique. Merci ; place à la démonstration. Tous les chiffres présentés viennent de sorties conservées dans le dépôt, et le rapport détaille chaque mesure.

## Démonstration en direct (5 minutes)

Préparation, avant la soutenance : `docker compose up -d`, attendre que `docker compose ps` montre `app` « Up ».
Ouvrir deux fenêtres : un terminal dans le dépôt et le navigateur sur http://localhost:8000.

| Minute | Qui | Commande ou action | Ce qu'on montre |
|---|---|---|---|
| 0:00 | Orateur 2 | `docker compose ps` puis `docker compose exec cassandra1 nodetool status colisexpress` | 3 nœuds `UN`, Neo4j, app |
| 0:40 | Orateur 1 | navigateur : http://localhost:8000, saisir `CX-0000001` | suivi public sans connexion (F3) |
| 1:10 | Orateur 1 | `docker compose exec app python -m src.cli q1 CX-0000001` | ordre de réception contre ordre de Lamport |
| 1:50 | Orateur 1 | `docker compose exec app python -m src.cli q2 AG-013 2026-10-01` puis `q3 AG-039 AG-008` | une partition lue ; Dijkstra dans Neo4j |
| 2:40 | Orateur 2 | `docker compose exec app python -m src.cli q4` puis `q5 2026-10-20` | colis en souffrance ; hubs saturés |
| 3:20 | Orateur 2 | `docker compose kill cassandra3` puis `docker compose exec app python -m src.cli q1 CX-0000001` | la lecture fonctionne avec un nœud en moins |
| 4:00 | Orateur 2 | `docker compose start cassandra3` puis `docker compose exec app python -m pytest -k course -q` | course sans LWT (xfail) et avec LWT (vert) |
| 4:40 | Orateur 1 | `docker compose exec app python -m src.cli a3` | agences les plus centrales |

En cas de problème : `./scripts/demo.sh` rejoue toute la démonstration en moins de 5 minutes.

## Questions probables du jury (réparties entre les deux membres)

| N° | Question | Qui répond | Réponse courte |
|---|---|---|---|
| 1 | Pourquoi Cassandra plutôt que MongoDB pour les événements ? | Orateur 1 | Écriture massive en ajout seul, lecture par clé connue, pair-à-pair sans primaire : la panne d'un nœud n'arrête pas les écritures. MongoDB aurait un primaire par jeu de répliques. |
| 2 | Pourquoi le jour dans la clé de partition de `evenements_par_agence_jour` ? | Orateur 1 | Pour borner la partition : sans lui, un hub accumulerait tous ses événements dans une seule partition. Avec lui, une partition fait environ [À MESURER : part_agence_moy] lignes. |
| 3 | Que se passe-t-il si on lit en ONE juste après une écriture en ONE ? | Orateur 2 | R + W = 2 ≤ N = 3 : on peut lire une copie pas encore à jour. C'est la cohérence à terme ; acceptable pour le suivi public. Pour une garantie, QUORUM/QUORUM (4 > 3). |
| 4 | À quoi sert `nodetool repair` si les hints existent ? | Orateur 2 | Les hints ne couvrent qu'une fenêtre limitée (3 h par défaut) et peuvent se perdre ; repair compare les copies (arbres de Merkle) et resynchronise tout. |
| 5 | Pourquoi Lamport ne se trompe-t-il jamais ? | Orateur 2 | Le colis porte la dernière valeur sur son étiquette ; chaque scan prend max(local, étiquette) + 1, donc strictement plus que le scan précédent du même colis. |
| 6 | Lamport donne-t-il l'heure réelle ? | Orateur 2 | Non : un ordre causal, pas une heure. Deux scans de colis différents peuvent avoir le même compteur ; on départage par terminal. |
| 7 | Qu'est-ce qu'une LWT et combien coûte-t-elle ? | Orateur 1 | Une mise à jour conditionnelle exécutée par consensus Paxos : plusieurs allers-retours entre les nœuds, donc plus lente qu'une écriture simple. Réservée à l'étiquette de Lamport. |
| 8 | Comment est calculée la centralité sans GDS ? | Orateur 2 | `apoc.algo.dijkstra` sur toutes les paires d'agences (1 225 chemins) ; on compte les passages par chaque agence intermédiaire. |
| 9 | Comment garantissez-vous la reproductibilité du générateur ? | Orateur 1 | Le hasard du colis i vient de Random(f"{graine}-{i}") ; les timeuuid sont construits avec ce hasard ; une tranche rejouée réécrit les mêmes clés. |
| 10 | Quelle est la plus grande limite du projet ? | Orateur 1 | Les trois nœuds tournent sur un seul ordinateur : l'expérience montre la logique de la réplication, pas les performances réelles d'un cluster. |

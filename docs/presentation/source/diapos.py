"""Contenu de la présentation (source unique pour le .pptx, le PDF et les notes orales).

Exposé de 10 minutes (version de la plateforme) : 15 diapositives d'environ 40 s, trois orateurs (trinôme)
à parts égales, environ 3 min 20 chacun.
Les jetons {{…}} sont remplacés par les valeurs MESURÉES (docs/rapport/resultats/, via construire.py du rapport).
"""
O1 = "Orateur 1 : [NOM PRÉNOM — MEMBRE 1] (awatnour410-boop)"
O2 = "Orateur 2 : [NOM PRÉNOM — MEMBRE 2] (Mkdf73)"
O3 = "Orateur 3 : [NOM PRÉNOM — MEMBRE 3]"

DIAPOS = [
    dict(titre="ColisExpress", orateur=O1, duree=25, type="titre",
         sous_titre="Suivi de colis interurbain avec Cassandra et Neo4j",
         puces=["IFT533 – Bases de données non structurées (NoSQL) — projet P11, trinôme",
                "[NOM PRÉNOM — MEMBRE 1] · [NOM PRÉNOM — MEMBRE 2] · [NOM PRÉNOM — MEMBRE 3]",
                "Enseignant : Daouda HASSANA DAOUDA — IUT de Ngaoundéré, 2026-2027"],
         note="Bonjour. Nous présentons ColisExpress, le sujet P11 : le suivi de colis d'un transporteur fictif, "
              "construit avec deux bases NoSQL, Cassandra et Neo4j. Je présente le contexte, les requêtes et le modèle ; "
              "le deuxième orateur présente le réseau, l'architecture et la panne ; le troisième présente l'ordre des "
              "événements, la concurrence, le réacheminement et les résultats."),
    dict(titre="50 agences, 3 millions de scans, des horloges qui dérivent", orateur=O1, duree=40,
         puces=["Chaque scan d'un colis (dépôt, transit, tri, arrivée, livraison) est un événement",
                "Volume de la fiche : 500 000 colis, 3 millions d'événements",
                "Un terminal peut être hors ligne : son scan arrive en retard",
                "Son horloge peut dériver : l'heure affichée est fausse",
                "Besoins : historique fiable, colis bloqués, itinéraires, disponibilité pendant une panne"],
         note="Le transporteur relie 50 agences. Chaque passage d'un colis devant un terminal produit un événement. "
              "La fiche demande 500 000 colis et 3 millions d'événements. Deux difficultés rendent le sujet intéressant : "
              "un terminal hors ligne envoie ses scans en retard, et son horloge peut dériver. L'ordre d'arrivée au serveur "
              "n'est donc pas l'ordre réel. Il faut pourtant donner un historique fiable au client, repérer les colis "
              "bloqués et rester disponible quand un serveur tombe."),
    dict(titre="Neuf requêtes pilotent le modèle", orateur=O1, duree=45,
         tableau=[["Q1", "Historique d'un colis"], ["Q2", "Colis arrivés dans une agence un jour donné"],
                  ["Q3", "Itinéraire le plus court pondéré"], ["Q4", "Colis en souffrance (> 72 h sans scan)"],
                  ["Q5", "Hubs saturés un jour donné"], ["Q6", "Suivi public (état courant)"],
                  ["Q7", "Colis déposés dans une agence un jour donné"], ["Q8", "Agences voisines"],
                  ["Q9", "Activité d'une agence jour par jour"]],
         puces=["+ 4 traitements : délai par liaison, livraison < 48 h, centralité, saturation"],
         note="Nous avons commencé par les requêtes, comme le demande le chapitre 3. La fiche en impose cinq ; nous en avons "
              "neuf, plus quatre traitements analytiques. Elles ont les mêmes numéros dans le README, la ligne de commande et "
              "le rapport. Deux définitions ont été fixées par nous : un colis est en souffrance s'il n'a pas été scanné depuis "
              "72 heures à la date de référence des données ; un hub est saturé si son flux dépasse 1,5 fois la moyenne des hubs."),
    dict(titre="Deux formes de données, deux bases", orateur=O1, duree=40,
         colonnes=[("Cassandra — événements", ["Ajout seul, écriture massive", "Lecture par clé : colis, agence-jour",
                                              "Pair-à-pair, RF réglable, disponible en panne"]),
                   ("Neo4j — réseau", ["50 agences, 92 liaisons", "Plus court chemin pondéré, voisins",
                                       "Centralité : parcours de toutes les paires"]),
                   ("Et le relationnel ?", ["Mieux : intégrité, transactions, SQL libre",
                                            "Moins bien : écriture répartie, panne du primaire, graphes récursifs"])],
         note="Les événements sont nombreux, jamais modifiés, lus par colis ou par agence et par jour : c'est le profil de "
              "Cassandra. Le réseau est petit mais interrogé par parcours : c'est le profil de Neo4j. Une base relationnelle "
              "ferait mieux pour l'intégrité, les transactions et les requêtes libres. Elle ferait moins bien pour écrire des "
              "millions d'événements sur plusieurs serveurs, pour continuer à écrire quand le serveur principal tombe, et pour "
              "les chemins dans un graphe."),
    dict(titre="Une table Cassandra par requête", orateur=O1, duree=45, image="cassandra.png",
         puces=["Clé de partition = égalité ; regroupement = tri", "(agence, jour) borne la partition : {{part_agence_moy}} lignes",
                "colis_non_livres partitionnée par agence (plus de partition unique)", "Un scan écrit 3 ou 4 tables : plan de mise à jour"],
         note="Chaque requête a sa table. Pour Q2, la clé de partition est le couple agence et jour : le jour borne la taille "
              "de la partition, comme le mois dans l'exemple du cours. Pour Q4, la première version mettait tous les colis non "
              "livrés dans une seule partition ; nous l'avons partitionnée par agence. Un scan est écrit dans trois ou quatre "
              "tables : c'est la dénormalisation, avec un plan de mise à jour, un lot journalisé dans l'application."),
    dict(titre="Le réseau dans Neo4j : chemins et centralité", orateur=O2, duree=40, image="neo4j.png",
         puces=["Q3 : Dijkstra exécuté dans Neo4j (APOC)", "A3 : agence la plus centrale : {{a3_top}}",
                "Codes d'agence jamais réattribués (séquence)", "Durées et distances simulées"],
         note="Le réseau est un graphe d'agences reliées par des liaisons pondérées par la durée. L'itinéraire Q3 est calculé "
              "dans Neo4j par la procédure Dijkstra d'APOC, incluse dans l'image. La centralité compte, pour chaque agence, les "
              "plus courts chemins qui la traversent : {{a3_top}} arrive en tête. Une séquence garantit qu'un code d'agence "
              "supprimé n'est jamais réattribué, sinon une nouvelle agence hériterait de l'historique de l'ancienne."),
    dict(titre="Trois nœuds, RF = 3, cinq commandes", orateur=O2, duree=40, image="architecture.png",
         puces=["cassandra1–3 : NetworkTopologyStrategy, 3 copies", "Authentification, secrets dans .env",
                "init idempotent, app Django + CLI", "git clone → cd → cp .env → up → demo.sh"],
         note="Docker Compose démarre trois nœuds Cassandra, l'un après l'autre, puis Neo4j. Chaque partition existe sur les trois "
              "nœuds. L'authentification est activée, le compte par défaut est désactivé et tous les secrets sont dans le fichier "
              ".env, qui n'est pas versionné. Le service init crée les rôles, le schéma et le réseau. Du clonage à la démonstration, "
              "il faut cinq commandes."),
    dict(titre="{{gen_colis}} colis, {{gen_evenements}} événements", orateur=O2, duree=40,
         puces=["Graine 42 : mêmes colis et mêmes identifiants à chaque exécution",
                "Tranches de 10 000 colis, point de reprise après chaque tranche",
                "Lots non journalisés d'une seule partition, écritures en ONE",
                "Mesuré : {{gen_duree}}, {{gen_vitesse}} colis/s sur un portable"],
         note="Le générateur est reproductible : tout le hasard d'un colis vient de la graine, y compris les identifiants des "
              "événements. Il écrit par tranches de dix mille colis et garde un point de reprise. C'est utile : la machine s'est "
              "éteinte pendant notre nuit de travail, et la génération repart toujours de la dernière tranche confirmée. Le volume "
              "complet a pris {{gen_duree}} sur notre portable."),
    dict(titre="Un nœud tombe pendant la charge", orateur=O2, duree=45, graphique="panne",
         puces=["ONE : {{taux_p2_ONE_e}} % d'écritures réussies", "QUORUM : {{taux_p2_QUORUM_e}} %",
                "ALL : {{taux_p2_ALL_e}} %", "Repair : {{panne_repair_s}} s ; écritures perdues : {{panne_perdues}}"],
         note="Expérience de panne : trois clients écrivent et lisent en continu, en ONE, QUORUM et ALL. Après {{panne_t1}} "
              "secondes, nous tuons le troisième nœud. Pendant la panne, ONE réussit {{taux_p2_ONE_e}} % des écritures, QUORUM "
              "{{taux_p2_QUORUM_e}} %, ALL {{taux_p2_ALL_e}} %. Nous redémarrons le nœud, lançons nodetool repair, puis relisons "
              "en ALL chaque écriture confirmée : {{panne_perdues}} perdue."),
    dict(titre="Le niveau de cohérence est un curseur", orateur=O2, duree=40, entete=True,
         tableau=[["Niveau (N = 3)", "Pendant la panne", "Garantie"],
                  ["ONE / ONE", "disponible", "R + W = 2 ≤ 3 : cohérence à terme"],
                  ["QUORUM / QUORUM", "disponible (2 nœuds sur 3)", "R + W = 4 > 3 : dernière écriture lue"],
                  ["ALL", "refuse", "cohérence, mais pas disponibilité"]],
         puces=["CAP : pendant la panne, ALL choisit C, ONE et QUORUM restent disponibles",
                "PACELC : sans panne, latence médiane d'écriture ONE {{lat_p1_ONE_e}} ms, QUORUM {{lat_p1_QUORUM_e}} ms, ALL {{lat_p1_ALL_e}} ms"],
         note="Le théorème CAP dit qu'en cas de partition il faut choisir entre cohérence et disponibilité. Avec ALL, le cluster "
              "refuse : il choisit la cohérence. Avec QUORUM, deux nœuds sur trois suffisent : il reste disponible et, si on lit "
              "et écrit en QUORUM, R plus W vaut 4, plus que N égal 3 : on lit toujours la dernière écriture. PACELC ajoute qu'en "
              "l'absence de panne, on paie la cohérence en latence. Nous avons donc choisi le niveau donnée par donnée."),
    dict(titre="Remettre les événements dans l'ordre", orateur=O3, duree=45, graphique="ordre",
         puces=["Horodatage du terminal : {{ordre_terminal_pct}} % de colis mal ordonnés",
                "timeuuid de réception : {{ordre_timeuuid_pct}} %", "Horloge de Lamport : {{ordre_lamport_pct}} %",
                "L = max(L local, étiquette du colis) + 1"],
         note="Trois façons d'ordonner l'historique. L'heure du terminal se trompe pour {{ordre_terminal_pct}} % des colis, à cause "
              "des horloges qui dérivent. Le timeuuid, l'heure de réception au serveur, se trompe pour {{ordre_timeuuid_pct}} %, à "
              "cause des scans envoyés en retard. L'horloge de Lamport ne se trompe jamais : chaque terminal garde un compteur, "
              "l'étiquette du colis porte la dernière valeur, et chaque scan prend le maximum des deux plus un."),
    dict(titre="Deux scans simultanés : la LWT corrige", orateur=O3, duree=40,
         code="UPDATE colis_statut SET statut = ?, lamport = ?, …\n WHERE numero_suivi = ?\n IF lamport = ?   -- LWT : Paxos",
         puces=["Test : 6 scans en même temps sur le même colis", "Sans LWT : étiquettes en double, mise à jour perdue (échec attendu)",
                "Avec LWT : valeurs 2 à 7, toutes distinctes (vert)", "Résultat CAS inconnu sous charge : lecture SERIAL"],
         note="Deux postes peuvent scanner le même colis au même instant. Chacun lit l'étiquette et écrit la valeur suivante : "
              "les deux écrivent la même, une mise à jour est perdue. Notre test lance six scans simultanés. Sans protection, il "
              "échoue, c'est la démonstration du problème. Avec une transaction légère, une mise à jour conditionnelle IF lamport "
              "égal la valeur lue, un seul scan gagne à chaque tour, les autres relisent, et le même test passe."),
    dict(titre="Trinôme : une liaison coupée, les colis réacheminés", orateur=O3, duree=40, entete=True,
         tableau=[["Coupure AG-035–AG-015 (volume complet)", "Mesuré"],
                  ["Colis en route examinés", "13 856"],
                  ["Colis réacheminés", "3 464"],
                  ["Colis sans autre chemin", "0"],
                  ["Surcoût moyen (durées simulées)", "3,91 h"]],
         puces=["LIAISON → LIAISON_COUPEE (APOC) : Dijkstra l'évite sans autre changement",
                "Un calcul par couple (agence courante, destination), journal dans Cassandra"],
         note="En trinôme, la fiche impose le réacheminement automatique quand une liaison est coupée. Une liaison coupée "
              "change de type dans Neo4j : Dijkstra, qui ne suit que les liaisons actives, l'évite sans aucune autre "
              "modification. Nous cherchons ensuite les colis non livrés dont l'itinéraire restant passait par cette liaison, "
              "nous recalculons leur chemin et nous journalisons chaque décision dans Cassandra. En coupant la liaison entre "
              "AG-035 et AG-015, 3 464 colis sont réacheminés en 41 secondes, aucun ne reste bloqué, pour 3,9 heures de "
              "détour en moyenne."),
    dict(titre="Analyses et index mesurés", orateur=O3, duree=40, graphique="index",
         puces=["A2 : {{a2_taux_livres}} % des colis livrés l'ont été en moins de 48 h",
                "A1 : délai médian par liaison ≈ durée du réseau + attente",
                "Cassandra : ALLOW FILTERING {{idx_c0_s}} s → index SAI {{idx_c1_s}} s → table dédiée {{idx_c2_s}} s",
                "Neo4j : {{idx_n0_hits}} → {{idx_n1_hits}} db hits avec l'index"],
         note="Les traitements analytiques tournent sur le jeu complet : {{a2_taux_livres}} % des colis livrés l'ont été en moins de "
              "48 heures. Pour les index, la même question, les colis non livrés d'une agence, prend {{idx_c0_s}} secondes avec "
              "ALLOW FILTERING, qui parcourt tout le cluster, {{idx_c1_s}} avec un index SAI, et {{idx_c2_s}} avec notre table "
              "dédiée, qui ne lit qu'une partition. Dans Neo4j, l'index sur le code d'agence fait passer de {{idx_n0_hits}} à "
              "{{idx_n1_hits}} accès."),
    dict(titre="Limites et ce que nous retenons", orateur=O3, duree=35,
         puces=["Limites : un seul PC, données simulées, Neo4j non distribué",
                "Le modèle découle des requêtes", "La cohérence se règle donnée par donnée",
                "L'ordre causal demande une horloge logique, pas l'heure", "Démonstration en direct : 5 minutes"],
         note="Nos limites : trois nœuds sur un seul ordinateur, des données simulées et un Neo4j non distribué. Nous retenons "
              "trois idées : le modèle découle des requêtes, la cohérence se règle donnée par donnée, et l'ordre de causalité "
              "demande une horloge logique. Merci ; place à la démonstration."),
]

# Compléments des notes orales (pour tenir environ 10 minutes à 130 mots par minute)
COMPLEMENTS = [
    "Toutes les données sont fictives et générées par un script ; le dépôt est public et se lance en cinq commandes.",
    "Le système doit donc écrire beaucoup, rester disponible quand un serveur tombe, et savoir reconstituer l'ordre réel "
    "des événements même quand les horloges mentent.",
    "Le type d'accès, égalité ou plage, a décidé des clés de chaque table. Une requête qui n'est pas dans cette liste "
    "demanderait une nouvelle table : c'est le prix du modèle guidé par les requêtes.",
    "C'est la persistance polyglotte décrite par Sadalage et Fowler : une base adaptée à chaque forme de données, au prix "
    "d'une cohérence à gérer nous-mêmes entre les deux bases, par le code d'agence.",
    "Nous avons aussi mesuré qu'une partition agence-jour reste petite, et que chaque requête de la liste ne lit qu'une "
    "partition, sauf Q4 qui en lit une par agence, en parallèle.",
    "Neo4j Community ne se distribue pas ; c'est pourquoi l'exigence de trois nœuds porte sur Cassandra, comme le prévoit "
    "le sujet pour les projets à dominante colonnes.",
    "Les vérifications de santé testent simplement l'ouverture des ports : nos premières vérifications lançaient une machine "
    "Java à chaque test et saturaient le portable.",
    "Les lots non journalisés ne regroupent que des lignes d'une même partition : ils n'ajoutent aucune coordination entre "
    "nœuds, ce qui rend le chargement plusieurs fois plus rapide.",
    "Les écritures confirmées pendant la panne ont été gardées par les autres nœuds sous forme de hints, puis rejouées ; "
    "le repair a ensuite comparé et resynchronisé les trois copies.",
    "Pour nos données, les scans sont en ONE car on ne doit jamais refuser un scan, et l'étiquette de Lamport passe par une "
    "transaction légère, car deux scans simultanés sont dangereux.",
    "Lamport donne l'ordre causal, pas l'heure : pour mesurer des durées, comme le délai par liaison, nous utilisons l'heure "
    "de réception au serveur et la médiane.",
    "Sous forte charge, une transaction légère peut répondre que son résultat est inconnu ; nous relisons alors en SERIAL "
    "pour savoir si notre mise à jour a été retenue avant de la rejouer.",
    "Un test d'intégration coupe la liaison, vérifie que le nouveau chemin l'évite et n'est jamais plus court, puis la "
    "rétablit et retrouve l'itinéraire d'origine.",
    "La centralité est calculée sans GDS, avec APOC, sur les 1 225 paires d'agences. Les hubs les plus centraux sont "
    "aussi ceux qui saturent le plus souvent.",
    "Tous les chiffres présentés viennent de sorties conservées dans le dépôt, et le rapport détaille chaque mesure.",
]
for _d, _c in zip(DIAPOS, COMPLEMENTS):
    _d["note"] = _d["note"] + " " + _c

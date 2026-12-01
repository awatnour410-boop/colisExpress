-- Schéma Cassandra de ColisExpress (P11). Une table par requête (chapitre 3, §3.7 ; Chebotko et al., 2015).
-- {KEYSPACE} est remplacé par scripts/init.py (keyspace principal ou de développement).
-- Facteur de réplication 3 sur le centre de données dc1 (exigence E3).

CREATE KEYSPACE IF NOT EXISTS {KEYSPACE}
  WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3};

-- Q1 (historique d'un colis) : une partition par colis.
-- event_id est un timeuuid fixé par le SERVEUR à la réception du scan : l'ordre de regroupement
-- est donc l'ordre de réception, qui peut différer de l'ordre réel (scans envoyés en retard).
CREATE TABLE IF NOT EXISTS {KEYSPACE}.evenements_par_colis (
  numero_suivi        text,
  event_id            timeuuid,   -- heure de réception (horloge du serveur)
  type_evenement      text,       -- DEPOT, TRANSIT, TRI, ARRIVEE, LIVRAISON
  agence_code         text,
  terminal_id         text,
  horodatage_terminal timestamp,  -- horloge du terminal, qui peut dériver (SIMULÉ)
  lamport             bigint,     -- horloge de Lamport du terminal au moment du scan
  rang_reel           int,        -- vérité du simulateur, sert seulement à évaluer les ordres
  PRIMARY KEY ((numero_suivi), event_id)
) WITH CLUSTERING ORDER BY (event_id ASC);

-- Q2, Q5, Q7, Q9 (activité d'une agence un jour donné) : partition (agence, jour de réception).
-- Le jour borne la taille de la partition (≈ 1 500 lignes en moyenne pour 3 M d'événements).
CREATE TABLE IF NOT EXISTS {KEYSPACE}.evenements_par_agence_jour (
  agence_code    text,
  jour           date,
  type_evenement text,
  event_id       timeuuid,
  numero_suivi   text,
  PRIMARY KEY ((agence_code, jour), type_evenement, event_id)
) WITH CLUSTERING ORDER BY (type_evenement ASC, event_id ASC);

-- Q6 / F3 (suivi public) : état courant d'un colis, une ligne par colis.
-- lamport = dernière valeur écrite sur l'étiquette du colis ; mise à jour par LWT (E5).
CREATE TABLE IF NOT EXISTS {KEYSPACE}.colis_statut (
  numero_suivi       text PRIMARY KEY,
  statut             text,
  dernier_event_at   timestamp,
  dernier_agence     text,
  livre              boolean,
  agence_depot       text,
  agence_destination text,
  depose_le          timestamp,
  lamport            bigint
);

-- Q4 / F4 (colis en souffrance) et indicateur de Q5 : colis non livrés, partitionnés par l'agence
-- du dernier scan (jamais une partition unique), triés du plus ancien scan au plus récent.
CREATE TABLE IF NOT EXISTS {KEYSPACE}.colis_non_livres (
  agence_code      text,
  dernier_event_at timestamp,
  numero_suivi     text,
  statut           text,
  PRIMARY KEY ((agence_code), dernier_event_at, numero_suivi)
) WITH CLUSTERING ORDER BY (dernier_event_at ASC, numero_suivi ASC);

-- Pour aller plus loin (trinôme) : réacheminement quand une liaison est coupée.
-- Une partition par coupure (liaison + instant) : journal borné des décisions de réacheminement.
CREATE TABLE IF NOT EXISTS {KEYSPACE}.reacheminements (
  liaison          text,           -- 'AG-035|AG-015' (codes triés)
  coupee_le        timestamp,
  numero_suivi     text,
  agence_courante  text,
  destination      text,
  ancien_chemin    list<text>,
  nouveau_chemin   list<text>,     -- vide si aucun autre chemin
  ancienne_duree_h double,
  nouvelle_duree_h double,
  PRIMARY KEY ((liaison, coupee_le), numero_suivi)
);

-- Métadonnées du jeu généré (graine, volume, date de référence de la simulation).
CREATE TABLE IF NOT EXISTS {KEYSPACE}.meta (
  cle    text PRIMARY KEY,
  valeur text
);

-- Expérience de panne (E4) : lignes d'essai, une partition par (essai, niveau de cohérence).
CREATE TABLE IF NOT EXISTS {KEYSPACE}.essais_panne (
  essai   text,
  niveau  text,
  numero  int,
  valeur  text,
  PRIMARY KEY ((essai, niveau), numero)
);

CREATE KEYSPACE IF NOT EXISTS colisexpress
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};

USE colisexpress;

CREATE TABLE IF NOT EXISTS evenements_par_colis (
  numero_suivi text,
  event_id timeuuid,
  type_evenement text,
  agence_code text,
  terminal_id text,
  horodatage_terminal timestamp,
  lamport bigint,
  PRIMARY KEY ((numero_suivi), event_id)
) WITH CLUSTERING ORDER BY (event_id ASC);

CREATE TABLE IF NOT EXISTS evenements_par_agence_jour (
  agence_code text,
  jour date,
  type_evenement text,
  event_id timeuuid,
  numero_suivi text,
  PRIMARY KEY ((agence_code, jour), type_evenement, event_id)
) WITH CLUSTERING ORDER BY (type_evenement ASC, event_id ASC);

CREATE TABLE IF NOT EXISTS colis_statut (
  numero_suivi text PRIMARY KEY,
  statut text,
  dernier_event_at timestamp,
  dernier_agence text,
  livre boolean
);
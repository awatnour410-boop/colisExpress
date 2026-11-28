USE colisexpress;
INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, agence_code, terminal_id, horodatage_terminal, lamport)
VALUES ('TEST-0001', now(), 'DEPOT', 'AG-044', 'T-044-01', '2026-11-12 10:00:00+0000', 1);
INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, agence_code, terminal_id, horodatage_terminal, lamport)
VALUES ('TEST-0001', now(), 'ARRIVEE', 'AG-039', 'T-039-02', '2026-11-12 14:30:00+0000', 2);
INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, event_id, numero_suivi)
VALUES ('AG-039', '2026-11-12', 'ARRIVEE', now(), 'TEST-0001');
INSERT INTO colis_statut (numero_suivi, statut, dernier_event_at, dernier_agence, livre)
VALUES ('TEST-0001', 'ARRIVEE', '2026-11-12 14:30:00+0000', 'AG-039', false);
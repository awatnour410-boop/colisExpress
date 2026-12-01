# Matrice de conformité finale (branche correctifs-p11)

Statuts : ✅ conforme · 🟡 partiel · ❌ manquant. Chaque statut est justifié par une commande exécutée le 01/12/2026
(sortie conservée dans ce dossier quand elle est longue).

## Fiche P11

| Code | Exigence | Statut | Preuve (commande exécutée → résultat) |
|---|---|---|---|
| F1 | Événements : une table par colis, une par agence et par jour | ✅ | `scripts/schema.cql` ; `python -m src.cli q1 CX-0000001` et `q2 AG-013 2026-10-01` → lignes renvoyées (`demo_*.txt`) |
| F2 | Réseau Neo4j ; plus court chemin pondéré (Dijkstra) | ✅ | `python -m src.cli q3 AG-039 AG-008` → AG-039 → AG-035 → AG-015 → AG-008, 18 h ; test `test_q3_dijkstra_neo4j_identique_au_calcul_python` vert |
| F3 | Suivi public d'un colis | ✅ | `curl http://localhost:8000/?numero=CX-0000001` → 200 (`web/fumee.txt`) |
| F4 | Colis en souffrance (> 72 h sans scan) | ✅ | `python -m src.cli q4` → `analyses.json` (q4) ; test `test_q4_colis_en_souffrance` vert |
| Q1 | Historique d'un colis | ✅ | `q1 CX-0000001` (`demo_*.txt`) |
| Q2 | Colis arrivés dans une agence un jour donné | ✅ | `q2 AG-013 2026-10-01` ; test `test_q2_arrivees_coherentes_avec_l_historique` vert |
| Q3 | Itinéraire entre deux agences | ✅ | `q3 AG-039 AG-008` (APOC dans Neo4j) |
| Q4 | Colis en souffrance | ✅ | `q4` (date de référence = fin des données) |
| Q5 | Agences de transit saturées | ✅ | `q5 2026-10-20` ; définition écrite (README, rapport §2.3) ; test `test_q5_agences_saturees` vert |
| D | 3 nœuds ; arrêt d'un nœud ; `nodetool repair` au retour | ✅ | `nodetool status colisexpress` (`nodetool_status.txt`) ; `./scripts/panne.sh` (`panne_*.md`) |
| C | Ordre terminal contre timeuuid, puis horloge de Lamport | ✅ | `python -m src.cli ordre` (`analyses.json`, clé ordre) ; `tests/test_lamport.py`, `tests/test_ordre.py` verts |
| A1 | Délai moyen par liaison | ✅ | `python -m src.cli a1` (`analyses.json`, clé a1) |
| A2 | Taux de livraison en moins de 48 h | ✅ | `python -m src.cli a2` sur tous les colis (`analyses.json`, clé a2) |
| A3 | Agences les plus centrales | ✅ | `python -m src.cli a3` (`analyses.json`, clé a3) |
| V | 50 agences, 500 000 colis, 3 M d'événements | ✅ | `./scripts/seed.sh 500000` → 500 000 colis, 2 972 870 événements en 2 h 10 min (`generation_colisexpress_500000.json`) |
| X | Pour aller plus loin (obligatoire en trinôme) : réacheminement quand une liaison est coupée | ✅ | `python -m src.cli couper AG-035 AG-015 --simulation` → 3 464 colis réacheminés, 0 sans chemin, surcoût moyen 3,91 h (`reacheminement_AG-035_AG-015.json`) ; test `test_reacheminement_quand_une_liaison_est_coupee` vert |

## Exigences communes (sujet §2)

| Code | Exigence | Statut | Preuve |
|---|---|---|---|
| E1 | Choix des bases et comparaison au relationnel | ✅ | README « Choix des bases » ; rapport partie 4 |
| E2 | ≥ 8 requêtes, modèle déduit, schéma dans `docs/modele/` | ✅ | 9 requêtes + 4 traitements (README, CLI, rapport) ; `docs/modele/*.svg`, `matrice_requetes.md` |
| E3 | 3 nœuds Cassandra, RF = 3, Docker Compose | ✅ | `docker compose ps` ; `nodetool status colisexpress` → 3 × UN, 100 % chacun |
| E4 | Panne pendant une charge, niveaux de cohérence, CAP/PACELC | ✅ | `./scripts/panne.sh` → ONE et QUORUM 100 %, ALL 4,2 % pendant l'arrêt ; repair 32 s ; 0 écriture perdue (`panne_20261201_0946.md`) |
| E5 | Mises à jour concurrentes : démonstration et correction (LWT), test | ✅ | `python -m pytest` → 18 passed, 1 xfailed (course sans LWT) ; ordres : terminal 15,35 %, timeuuid 6,52 %, Lamport 0 % sur 100 000 colis |
| E6 | ≥ 4 traitements analytiques | ✅ | A1, A2, A3, A4 (+ comparaison des ordres) : `scripts/collecter_resultats.py` → `analyses.json` |
| E7 | Générateur reproductible, graine fixe, volume de la fiche | ✅ | `tests/test_generateur.py` vert (même graine → mêmes identifiants, timeuuid et horloges) ; 500 000 colis / 2 972 870 événements |
| E8 | ≥ 2 requêtes mesurées avant/après index | ✅ | `python scripts/bench.py` → Cassandra 28,5 s → 7,7 s (SAI) → 77 ms (table dédiée) ; Neo4j 120 → 21 db hits (`index.md`) |
| E9 | API REST documentée ou CLI | ✅ | `python -m src.cli --help` ; README « Requêtes métier et traitements » |
| E10 | Tests automatisés + `scripts/demo.sh` | ✅ | pytest 18 passed + 1 xfailed (01/12, 11:15), Django 31 OK ; `./scripts/demo.sh` 2 min 40 s sur 500 000 colis (`demo_*.txt`) |
| E11 | Authentification des bases, secrets dans `.env`, `.env.example` | ✅ | `PasswordAuthenticator`, compte par défaut désactivé ; `git ls-files .env` → vide ; recherche de secrets dans le dépôt → aucun |
| E12 | Clonage → démonstration en 5 commandes | ✅ | clone vierge, projet `colistest2` : `up -d` 9 min 27 s, `demo.sh` 2 min 15 s, code 0 (`clone.json`, `clone_test.txt`) |

## Dépôt et rendu (sujet §1.3, §3, §4, §5)

| Code | Exigence | Statut | Preuve / raison |
|---|---|---|---|
| S1 | Structure imposée (§3.2) | ✅ | `README.md`, `docker-compose.yml`, `.env.example`, `data/`, `src/`, `scripts/`, `tests/`, `docs/modele/`, `docs/rapport/`, `docs/presentation/` |
| S2 | Dépôt de l'organisation ShadowcodeAcademy | 🟡 | n'existe pas encore (plateforme, 30/11) ; travail sur le dépôt awatnour410-boop/colisExpress, à transférer s'il apparaît |
| R1 | Chaque membre committe sous son compte | 🟡 | awatnour410-boop : 3 commits sur main ; Mkdf73 : branche correctifs-p11 ; le troisième membre doit aussi committer (noms, déclaration IA) |
| R2 | Aucun secret, aucun fichier > 10 Mo | ✅ | aucun mot de passe dans les fichiers suivis ; plus gros fichier suivi < 1 Mo (sauf PDF/PPTX, < 10 Mo) |
| R3 | Licence libre (MIT) | ✅ | `LICENSE` |
| R4 | Usage de l'IA déclaré dans le rapport | ✅ | rapport, partie 1 (à compléter par chaque membre) |
| L1 | Rapport PDF 20–35 pages, 12 parties, APA | ✅ | `docs/rapport/rapport.pdf` (`pdfinfo`) ; version Word modifiable `docs/rapport/rapport.docx` (Times New Roman, interligne 1,5) |
| L2 | PowerPoint 12–18 diapositives + PDF | ✅ | `docs/presentation/presentation.pptx` et `.pdf` (14 diapositives) |
| J2 | Étiquette v1.0 | 🟡 | à poser par l'étudiant après la fusion (commandes dans le guide) |
| J1 | Jalons J3, J7, J12, J16 (tickets, démo) | ❌ | non vérifiable / non faits sur ce dépôt (créé le 28/11) : question ouverte pour l'équipe |

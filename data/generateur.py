"""Générateur reproductible de ColisExpress (exigence E7, volume de la fiche P11).

DONNÉES ENTIÈREMENT FICTIVES ET SIMULÉES (trajets, durées, horloges, retards).

Principe :
  - colis i : hasard propre Random(f"{graine}-{i}") -> mêmes données à chaque exécution ;
  - trajet = plus court chemin (Dijkstra) dans le réseau lu dans Neo4j ;
  - chaque scan est fait par un terminal (3 par agence) dont l'horloge dérive :
    ±5 min en général, plusieurs heures pour 10 % de terminaux défaillants (SIMULÉ) ;
  - 5 % des scans sont transmis en retard au serveur (terminal hors ligne : 1 à 6 h) ;
  - event_id = timeuuid de RÉCEPTION, déterministe (dérivé de la graine) ;
  - horloge de Lamport par terminal (src/lamport.py), l'étiquette du colis servant de message ;
  - la simulation s'arrête à la date de référence FIN : les scans reçus après n'existent pas encore,
    certains colis sont donc encore en route.

Reprise après coupure : le travail est découpé en tranches (10 000 colis par défaut). Après chaque
tranche confirmée par Cassandra, l'état (prochaine tranche, compteurs de Lamport, statistiques)
est écrit dans data/reprise/. Relancer la même commande reprend à la tranche suivante ; une tranche
rejouée réécrit exactement les mêmes lignes (mêmes clés), donc sans doublon.

Usage : python data/generateur.py --colis 500000 [--graine 42] [--keyspace colisexpress]
"""
import argparse
import heapq
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from cassandra import ConsistencyLevel
from cassandra.concurrent import execute_concurrent
from cassandra.query import BatchStatement, BatchType
from cassandra.util import uuid_from_time

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from src import bases  # noqa: E402
from src.lamport import scanner  # noqa: E402

DEBUT = datetime(2026, 10, 1)            # début de la période simulée
DUREE = timedelta(days=40)
FIN = DEBUT + DUREE                       # date de référence : « maintenant » dans la simulation
P_BLOQUE = 0.015                          # colis qui s'arrêtent en route (perdus, bloqués)
P_RETARD = 0.05                           # scans transmis en retard (1 à 6 h)
P_TRI = 0.20                              # scan de tri après un transit
P_DEFAILLANT = 0.10                       # terminaux à l'horloge très décalée
TERMINAUX_PAR_AGENCE = 3
LIGNES_PAR_LOT = 30                       # lot non journalisé (même partition) : < 5 Kio
DOSSIER_REPRISE = RACINE / "data" / "reprise"
DOSSIER_RESULTATS = RACINE / "docs" / "rapport" / "resultats"


def lire_reseau():
    """Agences et liaisons depuis Neo4j, dans un ordre fixe (sinon Dijkstra pourrait varier)."""
    agences = [r["code"] for r in bases.cypher(
        "MATCH (a:Agence) WHERE a.active RETURN a.code AS code ORDER BY code")]
    graphe = {c: [] for c in agences}
    for r in bases.cypher("MATCH (a:Agence)-[l:LIAISON]->(b:Agence) "
                          "RETURN a.code AS a, b.code AS b, l.duree_h AS d ORDER BY a, b"):
        if r["a"] in graphe and r["b"] in graphe:
            graphe[r["a"]].append((r["b"], r["d"]))
            graphe[r["b"]].append((r["a"], r["d"]))
    return agences, graphe


class Simulateur:
    def __init__(self, agences, graphe, graine, total):
        self.agences, self.graphe, self.graine, self.total = agences, graphe, graine, total
        self.chemins = {}
        self.derives = {}

    def chemin(self, src, dst):
        """Dijkstra sur la durée (heures). Les liaisons sont parcourues dans les deux sens."""
        if (src, dst) not in self.chemins:
            dist, prec, file = {src: 0.0}, {}, [(0.0, src)]
            while file:
                d, u = heapq.heappop(file)
                if u == dst:
                    break
                if d > dist[u]:
                    continue
                for v, w in self.graphe[u]:
                    if d + w < dist.get(v, float("inf")):
                        dist[v], prec[v] = d + w, u
                        heapq.heappush(file, (d + w, v))
            trajet = [dst]
            while trajet[-1] != src:
                trajet.append(prec[trajet[-1]])
            trajet.reverse()
            etapes = [dist[trajet[k + 1]] - dist[trajet[k]] for k in range(len(trajet) - 1)]
            self.chemins[(src, dst)] = (trajet, etapes)
        return self.chemins[(src, dst)]

    def derive(self, terminal):
        """Décalage fixe de l'horloge d'un terminal, en secondes (SIMULÉ)."""
        if terminal not in self.derives:
            r = random.Random(f"{self.graine}-terminal-{terminal}")
            if r.random() < P_DEFAILLANT:
                self.derives[terminal] = r.choice((-1, 1)) * r.randint(3600, 6 * 3600)
            else:
                self.derives[terminal] = r.randint(-300, 300)
        return self.derives[terminal]

    def colis(self, i):
        """Scans réels du colis i : liste de dict (sans Lamport, calculé ensuite)."""
        rng = random.Random(f"{self.graine}-{i}")
        numero = f"CX-{i + 1:07d}"
        origine, destination = rng.sample(self.agences, 2)
        trajet, etapes = self.chemin(origine, destination)
        # dépôts répartis régulièrement sur la période (l'ordre des tranches suit le temps)
        t = DEBUT + (DUREE - timedelta(hours=1)) * ((i + rng.random()) / self.total)
        reels = [("DEPOT", origine, t)]
        for k in range(1, len(trajet) - 1):
            t += timedelta(hours=etapes[k - 1] + rng.random() * 2)
            reels.append(("TRANSIT", trajet[k], t))
            if rng.random() < P_TRI:
                t += timedelta(minutes=rng.randint(10, 60))
                reels.append(("TRI", trajet[k], t))
        t += timedelta(hours=etapes[-1] + rng.random() * 2)
        reels.append(("ARRIVEE", destination, t))
        t += timedelta(hours=1 + rng.random() * 23)
        reels.append(("LIVRAISON", destination, t))
        bloque = rng.random() < P_BLOQUE
        if bloque:
            reels = reels[: rng.randint(1, len(reels) - 1)]
        scans = []
        for rang, (typ, agence, vrai) in enumerate(reels, start=1):
            terminal = f"T-{agence[3:]}-{rng.randint(1, TERMINAUX_PAR_AGENCE):02d}"
            if rang > 1 and rng.random() < P_RETARD:          # le dépôt se fait au guichet, en ligne
                recu = vrai + timedelta(seconds=rng.randint(3600, 6 * 3600))
            else:
                recu = vrai + timedelta(seconds=rng.randint(1, 300))
            event_id = uuid_from_time(recu, node=rng.getrandbits(48), clock_seq=rng.getrandbits(14))
            scans.append({"numero": numero, "rang": rang, "type": typ, "agence": agence,
                          "terminal": terminal, "vrai": vrai, "recu": recu, "event_id": event_id,
                          "heure_terminal": vrai + timedelta(seconds=self.derive(terminal)),
                          "retard": recu - vrai > timedelta(minutes=30)})
        return numero, origine, destination, bloque, scans


def preparer(session):
    def p(cql):
        st = session.prepare(cql)
        st.consistency_level = ConsistencyLevel.ONE      # chargement en masse : ajout seul (C3)
        return st
    return {
        "colis": p("INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, agence_code, "
                   "terminal_id, horodatage_terminal, lamport, rang_reel) VALUES (?,?,?,?,?,?,?,?)"),
        "agence": p("INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, event_id, "
                    "numero_suivi) VALUES (?,?,?,?,?)"),
        "statut": p("INSERT INTO colis_statut (numero_suivi, statut, dernier_event_at, dernier_agence, livre, "
                    "agence_depot, agence_destination, depose_le, lamport) VALUES (?,?,?,?,?,?,?,?,?)"),
        "non_livre": p("INSERT INTO colis_non_livres (agence_code, dernier_event_at, numero_suivi, statut) "
                       "VALUES (?,?,?,?)"),
        "meta": p("INSERT INTO meta (cle, valeur) VALUES (?, ?)"),
    }


def lot(lignes, st):
    b = BatchStatement(batch_type=BatchType.UNLOGGED, consistency_level=ConsistencyLevel.ONE)
    for valeurs in lignes:
        b.add(st, valeurs)
    return (b, None)


def tranche(sim, debut, fin, compteurs, stats):
    """Calcule les écritures des colis [debut, fin). Met à jour compteurs et statistiques."""
    tous, infos = [], {}
    for i in range(debut, fin):
        numero, origine, destination, bloque, scans = sim.colis(i)
        infos[numero] = (origine, destination, bloque)
        tous.extend(scans)
    # Horloges de Lamport : scans traités dans l'ordre réel du temps (côté terminaux)
    tous.sort(key=lambda s: (s["vrai"], s["numero"], s["rang"]))
    etiquettes = defaultdict(int)
    for s in tous:
        s["lamport"] = scanner(compteurs, s["terminal"], etiquettes[s["numero"]])
        etiquettes[s["numero"]] = s["lamport"]
    # Le serveur ne connaît que les scans reçus avant la date de référence
    recus = [s for s in tous if s["recu"] < FIN]
    par_colis, par_partition = defaultdict(list), defaultdict(list)
    for s in recus:
        par_colis[s["numero"]].append(s)
        par_partition[(s["agence"], s["recu"].date())].append(s)
    return recus, par_colis, par_partition, infos


def ecritures(st, par_colis, par_partition, infos, stats):
    ordres = []
    for numero, scans in par_colis.items():
        ordres.append(lot([(numero, s["event_id"], s["type"], s["agence"], s["terminal"],
                            s["heure_terminal"], s["lamport"], s["rang"]) for s in scans], st["colis"]))
        dernier = max(scans, key=lambda s: s["lamport"])          # état courant = Lamport maximal
        depot = min(scans, key=lambda s: s["lamport"])
        origine, destination, bloque = infos[numero]
        livre = dernier["type"] == "LIVRAISON"
        ordres.append((st["statut"], (numero, dernier["type"], dernier["recu"], dernier["agence"], livre,
                                      origine, destination, depot["recu"], dernier["lamport"])))
        if not livre:
            ordres.append((st["non_livre"], (dernier["agence"], dernier["recu"], numero, dernier["type"])))
            stats["non_livres"] += 1
        stats["colis"] += 1
        stats["bloques"] += bloque
    for (agence, jour), scans in par_partition.items():
        for k in range(0, len(scans), LIGNES_PAR_LOT):
            ordres.append(lot([(agence, jour, s["type"], s["event_id"], s["numero"])
                               for s in scans[k:k + LIGNES_PAR_LOT]], st["agence"]))
    return ordres


def executer(session, ordres, concurrence):
    """Exécute en parallèle et rejoue ce qui a échoué (jusqu'à 10 essais)."""
    for essai in range(10):
        res = execute_concurrent(session, ordres, concurrency=concurrence, raise_on_first_error=False)
        ordres = [ordres[k] for k, (ok, _) in enumerate(res) if not ok]
        if not ordres:
            return
        print(f"    {len(ordres)} écritures à refaire (essai {essai + 1})", flush=True)
        time.sleep(min(60, 3 * (essai + 1)))
    raise SystemExit("Écritures impossibles : Cassandra surchargé ou arrêté. Relancer pour reprendre.")


def ecrire_json(chemin, donnees):
    """Écriture atomique (fichier temporaire puis renommage), robuste aux coupures."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, indent=1, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)


def main():
    p = argparse.ArgumentParser(description="Générateur reproductible ColisExpress")
    p.add_argument("--colis", type=int, default=5000)
    p.add_argument("--graine", type=int, default=42)
    p.add_argument("--tranche", type=int, default=10000)
    p.add_argument("--keyspace", default=bases.KEYSPACE)
    p.add_argument("--concurrence", type=int, default=96)
    p.add_argument("--recommencer", action="store_true", help="ignorer le point de reprise")
    a = p.parse_args()

    fichier = DOSSIER_REPRISE / f"generation_{a.keyspace}.json"
    etat = None
    if fichier.exists() and not a.recommencer:
        etat = json.loads(fichier.read_text(encoding="utf-8"))
        if (etat["graine"], etat["colis"], etat["tranche"]) != (a.graine, a.colis, a.tranche):
            raise SystemExit(f"Point de reprise pour d'autres paramètres ({fichier}). "
                             "Utiliser les mêmes paramètres ou --recommencer.")
    if etat is None:
        etat = {"graine": a.graine, "colis": a.colis, "tranche": a.tranche, "prochain": 0,
                "compteurs": {}, "stats": dict.fromkeys(
                    ["colis", "evenements", "retards", "bloques", "non_livres"], 0),
                "par_type": {}, "duree_s": 0.0, "debut": datetime.now().isoformat(timespec="seconds")}
    if etat["prochain"] >= a.colis:
        print(f"Génération déjà terminée ({a.colis} colis) : rien à faire.")
        return

    agences, graphe = lire_reseau()
    if len(agences) < 2:
        raise SystemExit("Réseau absent de Neo4j : lancer d'abord scripts/init.py")
    print(f"Réseau : {len(agences)} agences | keyspace {a.keyspace} | {a.colis} colis | graine {a.graine}"
          + (f" | reprise au colis {etat['prochain']}" if etat["prochain"] else ""), flush=True)
    session = bases.cassandra(a.keyspace)
    st = preparer(session)
    sim = Simulateur(agences, graphe, a.graine, a.colis)
    compteurs, stats = etat["compteurs"], Counter(etat["stats"])
    par_type = Counter(etat["par_type"])

    while etat["prochain"] < a.colis:
        t0 = time.time()
        debut = etat["prochain"]
        fin = min(debut + a.tranche, a.colis)
        recus, par_colis, par_partition, infos = tranche(sim, debut, fin, compteurs, stats)
        executer(session, ecritures(st, par_colis, par_partition, infos, stats), a.concurrence)
        stats["evenements"] += len(recus)
        stats["retards"] += sum(s["retard"] for s in recus)
        par_type.update(s["type"] for s in recus)
        etat.update(prochain=fin, compteurs=compteurs, stats=dict(stats), par_type=dict(par_type),
                    duree_s=etat["duree_s"] + time.time() - t0)
        ecrire_json(fichier, etat)                      # point de reprise APRÈS confirmation
        reste = (a.colis - fin) / max(fin / etat["duree_s"], 1e-6)
        print(f"  {fin:>7} / {a.colis} colis | {stats['evenements']:>8} événements | "
              f"{time.time() - t0:5.1f} s la tranche | reste ≈ {reste / 60:.0f} min", flush=True)

    duree = etat["duree_s"]
    meta = {"graine": a.graine, "colis": stats["colis"], "evenements": stats["evenements"],
            "date_reference": FIN.isoformat(), "debut_simulation": DEBUT.isoformat()}
    executer(session, [(st["meta"], (k, str(v))) for k, v in meta.items()], 8)
    bilan = {**meta, "keyspace": a.keyspace, "duree_generation_s": round(duree, 1),
             "colis_par_seconde": round(stats["colis"] / max(duree, 1e-6), 1),
             "evenements_par_colis": round(stats["evenements"] / max(stats["colis"], 1), 3),
             "colis_bloques": stats["bloques"], "colis_non_livres_a_la_reference": stats["non_livres"],
             "scans_recus_en_retard": stats["retards"], "evenements_par_type": dict(par_type),
             "terminaux_defaillants": sum(abs(sim.derive(f"T-{c[3:]}-{k:02d}")) >= 3600
                                         for c in agences for k in range(1, TERMINAUX_PAR_AGENCE + 1)),
             "terminaux": len(agences) * TERMINAUX_PAR_AGENCE, "lance_le": etat["debut"],
             "fini_le": datetime.now().isoformat(timespec="seconds")}
    ecrire_json(DOSSIER_RESULTATS / f"generation_{a.keyspace}_{a.colis}.json", bilan)
    print("\n=== Bilan ===")
    for k, v in bilan.items():
        print(f"  {k} : {v}")


if __name__ == "__main__":
    main()

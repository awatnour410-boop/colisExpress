import argparse, heapq, random, time
from datetime import datetime, timedelta
from cassandra.util import uuid_from_time

BASE = datetime(2026, 10, 1)   # début de la période simulée
P_BLOQUE = 0.015               # colis qui s'arrêtent en route
P_RETARD = 0.05                # événements reçus en retard
P_TRI = 0.20                   # chance d'un scan de tri après chaque transit

def lire_reseau():
    from neo4j import GraphDatabase
    drv = GraphDatabase.driver("bolt://127.0.0.1:7687", auth=("neo4j", "password123"))
    with drv.session() as s:
        agences = [r["code"] for r in s.run("MATCH (a:Agence) RETURN a.code AS code ORDER BY code")]
        graphe = {c: [] for c in agences}
        for r in s.run("MATCH (a:Agence)-[l:LIAISON]->(b:Agence) RETURN a.code AS a, b.code AS b, l.duree_h AS d"):
            graphe[r["a"]].append((r["b"], r["d"]))
            graphe[r["b"]].append((r["a"], r["d"]))
    drv.close()
    return agences, graphe

class Generateur:
    def __init__(self, agences, graphe, seed):
        self.agences, self.graphe, self.seed = agences, graphe, seed
        self.cache, self.derive = {}, {}
        self.nb_bloques = self.nb_retards = self.nb_events = 0

    def chemin(self, src, dst):
        if (src, dst) in self.cache:
            return self.cache[(src, dst)]
        dist, prev, pq = {src: 0.0}, {}, [(0.0, src)]
        while pq:
            d, u = heapq.heappop(pq)
            if u == dst:
                break
            if d > dist[u]:
                continue
            for v, w in self.graphe[u]:
                nd = d + w
                if nd < dist.get(v, 1e18):
                    dist[v], prev[v] = nd, u
                    heapq.heappush(pq, (nd, v))
        path = [dst]
        while path[-1] != src:
            path.append(prev[path[-1]])
        path.reverse()
        legs = [dist[path[i + 1]] - dist[path[i]] for i in range(len(path) - 1)]
        self.cache[(src, dst)] = (path, legs)
        return path, legs

    def terminal(self, rng, agence):
        t = f"T-{agence[3:]}-{rng.randint(1, 3):02d}"
        if t not in self.derive:                      # dérive fixe par terminal
            self.derive[t] = random.Random(f"{self.seed}-{t}").randint(-300, 300)
        return t, self.derive[t]

    def colis(self, i):
        rng = random.Random(f"{self.seed}-{i}")       # hasard propre à chaque colis
        numero = f"CX-{i + 1:07d}"
        o, d = rng.sample(self.agences, 2)
        path, legs = self.chemin(o, d)
        t = BASE + timedelta(days=rng.random() * 40, seconds=rng.randint(0, 86399))
        steps = [("DEPOT", o, t)]
        for k in range(1, len(path) - 1):
            t += timedelta(hours=legs[k - 1] + rng.random() * 2)
            steps.append(("TRANSIT", path[k], t))
            if rng.random() < P_TRI:
                t += timedelta(minutes=rng.randint(10, 60))
                steps.append(("TRI", path[k], t))
        t += timedelta(hours=legs[-1] + rng.random() * 2)
        steps.append(("ARRIVEE", d, t))
        t += timedelta(hours=1 + rng.random() * 23)
        steps.append(("LIVRAISON", d, t))
        if rng.random() < P_BLOQUE:
            steps = steps[: rng.randint(1, len(steps) - 1)]
            self.nb_bloques += 1
        ev, ag = [], []
        for n, (typ, agence, vrai) in enumerate(steps, start=1):
            tid, dr = self.terminal(rng, agence)
            if rng.random() < P_RETARD:
                recu = vrai + timedelta(hours=1 + rng.random() * 5)
                self.nb_retards += 1
            else:
                recu = vrai + timedelta(seconds=rng.randint(0, 300))
            eid = uuid_from_time(recu, node=rng.getrandbits(48), clock_seq=rng.getrandbits(14))
            ev.append((numero, eid, typ, agence, tid, vrai + timedelta(seconds=dr), n))
            ag.append((agence, vrai.date(), typ, eid, numero))
        typ, agence, vrai = steps[-1]
        st = (numero, typ, vrai, agence, typ == "LIVRAISON")
        self.nb_events += len(ev)
        return ev, ag, st

def ecrire(session, stmt, rows):
    from cassandra.concurrent import execute_concurrent_with_args
    for essai in range(6):
        res = execute_concurrent_with_args(session, stmt, rows, concurrency=64, raise_on_first_error=False)
        rows = [rows[k] for k, (ok, _) in enumerate(res) if not ok]
        if not rows:
            return
        print(f"    {len(rows)} écritures à refaire (essai {essai + 1})")
        time.sleep(2 * (essai + 1))
    raise RuntimeError("Écritures impossibles : Cassandra est surchargé ou arrêté")

def main():
    from cassandra.cluster import Cluster
    p = argparse.ArgumentParser()
    p.add_argument("--colis", type=int, default=5000)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--debut", type=int, default=0, help="reprendre au colis numéro N (sans vider les tables)")
    a = p.parse_args()

    agences, graphe = lire_reseau()
    print(f"Réseau lu dans Neo4j : {len(agences)} agences")
    if len(agences) != 50:
        raise SystemExit("Neo4j ne contient pas les 50 agences : relance d'abord neo4j_reseau.cypher")
    cluster = Cluster(["127.0.0.1"], port=9042, control_connection_timeout=30)
    session = cluster.connect("colisexpress")
    session.default_timeout = 60
    if a.debut == 0:
        for t in ("evenements_par_colis", "evenements_par_agence_jour", "colis_statut"):
            session.execute(f"TRUNCATE {t}", timeout=300)
        print("Tables vidées")
    else:
        print(f"Reprise au colis {a.debut} (tables conservées)")
    ins_ev = session.prepare("INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, agence_code, terminal_id, horodatage_terminal, lamport) VALUES (?,?,?,?,?,?,?)")
    ins_ag = session.prepare("INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, event_id, numero_suivi) VALUES (?,?,?,?,?)")
    ins_st = session.prepare("INSERT INTO colis_statut (numero_suivi, statut, dernier_event_at, dernier_agence, livre) VALUES (?,?,?,?,?)")

    g = Generateur(agences, graphe, a.seed)
    t0, pas = time.time(), 2000
    for debut in range(a.debut, a.colis, pas):
        fin = min(debut + pas, a.colis)
        ev, ag, st = [], [], []
        for i in range(debut, fin):
            e, x, s = g.colis(i)
            ev += e; ag += x; st.append(s)
        for stmt, rows in ((ins_ev, ev), (ins_ag, ag), (ins_st, st)):
            ecrire(session, stmt, rows)
        fait = fin - a.debut
        vitesse = fait / max(time.time() - t0, 1e-6)
        reste = (a.colis - fin) / vitesse if vitesse else 0
        print(f"  {fin} / {a.colis} colis écrits | {time.time() - t0:.0f} s | reste environ {reste / 60:.0f} min")

    n = a.colis - a.debut
    print("\n=== Résumé de cette exécution ===")
    print(f"Colis : {n} | événements : {g.nb_events} (moyenne {g.nb_events / n:.2f} par colis)")
    print(f"Colis jamais livrés : {g.nb_bloques} ({100 * g.nb_bloques / n:.1f} %)")
    print(f"Événements reçus en retard : {g.nb_retards} ({100 * g.nb_retards / g.nb_events:.1f} %)")
    print(f"Durée : {(time.time() - t0) / 60:.1f} min")
    print("\nHistorique du colis CX-0000001 (ordre d'arrivée en base) :")
    for r in session.execute("SELECT type_evenement, agence_code, lamport FROM evenements_par_colis WHERE numero_suivi=%s", ["CX-0000001"]):
        print("  ", r.type_evenement, r.agence_code, "lamport", r.lamport)
    cluster.shutdown()

if __name__ == "__main__":
    main()
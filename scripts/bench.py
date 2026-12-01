"""Mesures avant / après index (exigence E8). Sorties brutes dans docs/rapport/resultats/.

Mesure 1 — Cassandra, TRACING : « colis non livrés dont le dernier scan est à l'agence X ».
  a) sans index : SELECT … FROM colis_statut WHERE livre = false AND dernier_agence = ? ALLOW FILTERING
     (parcours de TOUTES les partitions du cluster) ;
  b) avec index SAI sur colis_statut(livre) et colis_statut(dernier_agence) : même requête sans ALLOW FILTERING ;
  c) table dédiée colis_non_livres (choix du modèle) : lecture d'une seule partition.
Mesure 2 — Neo4j, PROFILE : MATCH (a:Agence {code: …})-[:LIAISON]-(b)
  sans index (contrainte d'unicité supprimée) puis avec (contrainte recréée).

Usage (conteneur app, droits administrateur lus dans .env) : python scripts/bench.py [--agence AG-001]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from cassandra import ConsistencyLevel
from cassandra.query import SimpleStatement

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from src import bases  # noqa: E402

SORTIE = RACINE / "docs" / "rapport" / "resultats"


def mesurer_cql(s, cql, params, nom, brut, essais=3, page=5000):
    """Mesure avec nouvelles tentatives : un réplica surchargé peut renvoyer un échec ponctuel."""
    for k in range(essais):
        r = _mesurer_cql(s, cql, params, nom, brut, page)
        r["tentative"] = k + 1
        if r["ok"]:
            return r
        time.sleep(5)
    return r


def _mesurer_cql(s, cql, params, nom, brut, page=5000):
    """Exécute la requête avec traçage, page par page. Renvoie durée, lignes, événements de trace."""
    st = SimpleStatement(cql, fetch_size=page, consistency_level=ConsistencyLevel.ONE)
    t0 = time.time()
    try:
        rs = s.execute(st, params, trace=True, timeout=120)
        lignes = 0
        traces = []
        while True:
            lignes += len(rs.current_rows)
            traces.append(rs.get_query_trace(max_wait_sec=30))
            if not rs.has_more_pages:
                break
            rs.fetch_next_page()
        duree = time.time() - t0
        evenements = [e for tr in traces for e in tr.events]
        brut.append(f"===== {nom}\n{cql}  {params}\n"
                    + "\n".join(f"{e.source_elapsed}  {e.source}  {e.description}" for e in evenements))
        return {"requete": nom, "ok": True, "duree_client_s": round(duree, 3),
                "duree_coordinateur_ms": round(sum(tr.duration.total_seconds() for tr in traces) * 1000, 1),
                "lignes": lignes, "pages": len(traces), "evenements_trace": len(evenements),
                "noeuds_sollicites": len({str(e.source) for e in evenements})}
    except Exception as e:  # noqa: BLE001
        return {"requete": nom, "ok": False, "erreur": type(e).__name__, "detail": str(e)[:200],
                "duree_client_s": round(time.time() - t0, 3)}


def total_db_hits(plan):
    return plan.get("dbHits", 0) + sum(total_db_hits(c) for c in plan.get("children", []))


def operateurs(plan):
    return [plan.get("operatorType", "?")] + [o for c in plan.get("children", []) for o in operateurs(c)]


def profiler(code, nom):
    with bases.neo4j().session() as ses:
        res = ses.run("PROFILE MATCH (a:Agence {code: $code})-[:LIAISON]-(b:Agence) RETURN b.code AS code",
                      code=code)
        lignes = len(list(res))
        resume = res.consume()
    plan = resume.profile
    return {"requete": nom, "lignes": lignes, "db_hits": total_db_hits(plan), "operateurs": operateurs(plan),
            "duree_ms": resume.result_available_after + resume.result_consumed_after}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--agence", default="AG-001")
    p.add_argument("--keyspace", default=bases.KEYSPACE)
    a = p.parse_args()
    admin = bases.nouveau_cluster(os.environ["CASSANDRA_ADMIN_USER"], os.environ["CASSANDRA_ADMIN_PASSWORD"])
    s = admin.connect(a.keyspace)
    brut, res_c = [], []
    requete = "SELECT numero_suivi, statut FROM colis_statut WHERE livre = false AND dernier_agence = %s"

    print("Mesure 1 — Cassandra (TRACING)")
    for nom in ("colis_statut_livre_sai", "colis_statut_agence_sai"):
        s.execute(f"DROP INDEX IF EXISTS {nom}", timeout=180)
    # Pages de 100 lignes : avec 5 000, chaque réplica parcourt toute la table pour remplir une page et
    # dépasse son délai de lecture (5 s) -> ReadFailure (constaté, voir le rapport).
    res_c.append(mesurer_cql(s, requete + " ALLOW FILTERING", [a.agence], "a) sans index (ALLOW FILTERING, pages de 100)",
                             brut, page=100))
    print("  ", res_c[-1])
    s.execute("CREATE INDEX IF NOT EXISTS colis_statut_livre_sai ON colis_statut (livre) USING 'sai'", timeout=180)
    s.execute("CREATE INDEX IF NOT EXISTS colis_statut_agence_sai ON colis_statut (dernier_agence) USING 'sai'", timeout=180)
    for _ in range(120):                       # attendre la construction des index (vue système de SAI)
        try:
            construits = s.execute("SELECT index_name, is_queryable FROM system_views.sai_column_indexes "
                                   "WHERE keyspace_name = %s ALLOW FILTERING", [a.keyspace]).all()
            if sum(1 for r in construits if r.is_queryable) >= 2:
                break
        except Exception:  # noqa: BLE001  (vue absente : on attend un délai fixe)
            time.sleep(30)
            break
        time.sleep(5)
    for _ in range(30):                         # attendre que l'index réponde sur tous les nœuds
        try:
            s.execute(SimpleStatement(requete + " LIMIT 1", consistency_level=ConsistencyLevel.ALL), [a.agence], timeout=30)
            break
        except Exception:  # noqa: BLE001
            time.sleep(20)
    res_c.append(mesurer_cql(s, requete, [a.agence], "b) avec index SAI (livre, dernier_agence), pages de 100", brut,
                             page=100))
    print("  ", res_c[-1])
    res_c.append(mesurer_cql(s, "SELECT numero_suivi, statut FROM colis_non_livres WHERE agence_code = %s",
                             [a.agence], "c) table dédiée colis_non_livres (une partition)", brut))
    print("  ", res_c[-1])
    for nom in ("colis_statut_livre_sai", "colis_statut_agence_sai"):   # le modèle n'en a pas besoin
        s.execute(f"DROP INDEX IF EXISTS {nom}", timeout=180)
    admin.shutdown()

    print("Mesure 2 — Neo4j (PROFILE)")
    bases.cypher("DROP CONSTRAINT agence_code IF EXISTS")
    time.sleep(2)
    res_n = [profiler("AG-039", "sans index (contrainte supprimée)")]
    bases.cypher("CREATE CONSTRAINT agence_code IF NOT EXISTS FOR (x:Agence) REQUIRE x.code IS UNIQUE")
    bases.cypher("CALL db.awaitIndexes(60)")
    res_n.append(profiler("AG-039", "avec index (contrainte d'unicité)"))
    for r in res_n:
        print("  ", r)

    horodatage = datetime.now().strftime("%Y%m%d_%H%M")
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / f"index_traces_{horodatage}.txt").write_text("\n\n".join(brut), encoding="utf-8")
    resultat = {"date": horodatage, "keyspace": a.keyspace, "agence": a.agence,
                "cassandra": res_c, "neo4j": res_n}
    (SORTIE / "index.json").write_text(json.dumps(resultat, indent=1, ensure_ascii=False), encoding="utf-8")
    md = ["# Mesures avant / après index (E8)", "",
          f"Mesuré le {horodatage}, keyspace `{a.keyspace}`, agence {a.agence}. Traces brutes : "
          f"`index_traces_{horodatage}.txt`.", "", "## Cassandra (TRACING ON, cohérence ONE)", "",
          "| Requête | Résultat | Durée client (s) | Durée coordinateur (ms) | Lignes | Pages | Événements de trace | Nœuds |",
          "|---|---|---|---|---|---|---|---|"]
    for r in res_c:
        if r["ok"]:
            md.append(f"| {r['requete']} | ok | {r['duree_client_s']} | {r['duree_coordinateur_ms']} | {r['lignes']} "
                      f"| {r['pages']} | {r['evenements_trace']} | {r['noeuds_sollicites']} |")
        else:
            md.append(f"| {r['requete']} | échec : {r['erreur']} | {r['duree_client_s']} | — | — | — | — | — |")
    md += ["", "## Neo4j (PROFILE)", "", "| Requête | Lignes | db hits | Opérateurs | Durée (ms) |", "|---|---|---|---|---|"]
    for r in res_n:
        md.append(f"| {r['requete']} | {r['lignes']} | {r['db_hits']} | {' → '.join(r['operateurs'])} | {r['duree_ms']} |")
    (SORTIE / "index.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Résultats : {SORTIE / 'index.md'}")


if __name__ == "__main__":
    main()

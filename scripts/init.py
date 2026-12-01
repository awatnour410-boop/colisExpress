"""Initialisation idempotente de ColisExpress (service « init » de docker compose).

Étapes (chacune peut être rejouée sans dommage) :
  1. Cassandra : réplication de system_auth à 3, rôle administrateur lu dans .env,
     désactivation du compte par défaut cassandra/cassandra (E11).
  2. Cassandra : keyspace (RF = 3) et tables de scripts/schema.cql, rôle applicatif aux droits limités.
  3. Neo4j : contrainte d'unicité, réseau des 50 agences (data/reseau.cypher).
  4. Jeu de démonstration (DEMO_COLIS colis, graine GRAINE) s'il n'est pas déjà chargé.

Usage : python scripts/init.py [--keyspace colisexpress_dev] [--sans-donnees]
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from cassandra import AuthenticationFailed
from cassandra.cluster import NoHostAvailable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import bases  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
ADMIN = os.environ["CASSANDRA_ADMIN_USER"]
ADMIN_MDP = os.environ["CASSANDRA_ADMIN_PASSWORD"]
APP = os.environ["CASSANDRA_APP_USER"]
APP_MDP = os.environ["CASSANDRA_APP_PASSWORD"]


def connecter(utilisateur, mdp, essais=40):
    """Connexion avec plusieurs essais : le compte par défaut apparaît ~10 s après le démarrage."""
    for i in range(essais):
        cluster = bases.nouveau_cluster(utilisateur, mdp)
        try:
            return cluster, cluster.connect()
        except NoHostAvailable as e:
            cluster.shutdown()
            erreurs = list(e.errors.values())
            if erreurs and all(isinstance(x, AuthenticationFailed) for x in erreurs):
                raise AuthenticationFailed(str(e))
            print(f"  Cassandra pas encore prête ({i + 1}/{essais})…", flush=True)
            time.sleep(5)
    raise SystemExit("Cassandra injoignable")


def preparer_comptes():
    """Crée l'administrateur et désactive cassandra/cassandra. Renvoie une session administrateur."""
    try:
        cluster, s = connecter(ADMIN, ADMIN_MDP, essais=3)
        print("1. Administrateur Cassandra déjà en place")
        return cluster, s
    except (AuthenticationFailed, SystemExit):
        pass
    print("1. Premier démarrage : configuration de l'authentification")
    for i in range(40):
        try:
            cluster, s = connecter("cassandra", "cassandra", essais=1)
            break
        except (AuthenticationFailed, SystemExit):
            print(f"  compte par défaut pas encore créé ({i + 1}/40)…", flush=True)
            time.sleep(5)
    else:
        raise SystemExit("Impossible de se connecter : ni l'administrateur de .env ni le compte par défaut")
    # Les rôles doivent être répliqués sur les 3 nœuds, sinon une panne bloque les connexions.
    s.execute("ALTER KEYSPACE system_auth WITH replication = "
              "{'class': 'NetworkTopologyStrategy', 'dc1': 3}")
    s.execute("CREATE ROLE IF NOT EXISTS %s WITH SUPERUSER = true AND LOGIN = true AND PASSWORD = %%s" % ADMIN,
              [ADMIN_MDP])
    cluster.shutdown()
    cluster, s = connecter(ADMIN, ADMIN_MDP)
    s.execute("ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false")
    print("   administrateur créé, compte par défaut désactivé")
    return cluster, s


def appliquer_schema(s, keyspace):
    texte = (RACINE / "scripts" / "schema.cql").read_text(encoding="utf-8")
    lignes = [l for l in texte.splitlines() if not l.strip().startswith("--")]
    for instruction in "\n".join(lignes).split(";"):
        if instruction.strip():
            s.execute(instruction.replace("{KEYSPACE}", keyspace), timeout=120)
    # Rôle applicatif : lecture et écriture des données, pas de modification du schéma.
    existe = s.execute("SELECT role FROM system_auth.roles WHERE role = %s", [APP]).one()
    if existe:
        # rôle déjà là : on aligne son mot de passe sur .env (Cassandra 5 limite ce changement
        # à un toutes les 5 s, d'où la nouvelle tentative)
        for essai in range(3):
            try:
                s.execute("ALTER ROLE %s WITH PASSWORD = %%s" % APP, [APP_MDP])
                break
            except NoHostAvailable:
                time.sleep(6)
    else:
        s.execute("CREATE ROLE %s WITH LOGIN = true AND PASSWORD = %%s" % APP, [APP_MDP])
    s.execute(f"GRANT SELECT ON KEYSPACE {keyspace} TO {APP}")
    s.execute(f"GRANT MODIFY ON KEYSPACE {keyspace} TO {APP}")
    print(f"2. Keyspace {keyspace} (RF = 3) et tables à jour, rôle {APP} autorisé")


def preparer_neo4j():
    for i in range(30):
        try:
            bases.cypher("RETURN 1")
            break
        except Exception:
            print(f"  Neo4j pas encore prêt ({i + 1}/30)…", flush=True)
            time.sleep(5)
    texte = (RACINE / "data" / "reseau.cypher").read_text(encoding="utf-8")
    lignes = [l for l in texte.splitlines() if not l.strip().startswith("//")]
    for instruction in "\n".join(lignes).split(";"):
        if instruction.strip():
            bases.cypher(instruction)
    n = bases.cypher("MATCH (a:Agence) RETURN count(a) AS n")[0]["n"]
    l = bases.cypher("MATCH ()-[l:LIAISON]->() RETURN count(l) AS n")[0]["n"]
    print(f"3. Neo4j : {n} agences, {l} liaisons")


def charger_demo(keyspace):
    s = bases.cassandra(keyspace)
    if s.execute("SELECT numero_suivi FROM colis_statut WHERE numero_suivi = 'CX-0000001'").one():
        print("4. Données déjà chargées : rien à faire")
        return
    n = os.environ.get("DEMO_COLIS", "5000")
    graine = os.environ.get("GRAINE", "42")
    print(f"4. Chargement du jeu de démonstration : {n} colis, graine {graine}")
    subprocess.run([sys.executable, str(RACINE / "data" / "generateur.py"), "--colis", n,
                    "--graine", graine, "--keyspace", keyspace], check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--keyspace", default=bases.KEYSPACE)
    p.add_argument("--sans-donnees", action="store_true")
    a = p.parse_args()
    cluster, s = preparer_comptes()
    appliquer_schema(s, a.keyspace)
    cluster.shutdown()
    preparer_neo4j()
    if not a.sans_donnees:
        charger_demo(a.keyspace)
    print("Initialisation terminée.")


if __name__ == "__main__":
    main()

"""Requêtes métier (Q1–Q9) et traitements analytiques (A1–A4) de ColisExpress.

Chaque requête Cassandra lit UNE table conçue pour elle (modèle guidé par les requêtes) ;
les requêtes de graphe s'exécutent dans Neo4j (Cypher + APOC, inclus dans l'image neo4j:5).
Les fonctions renvoient des structures Python simples, affichées par la CLI (src/cli.py)
et réutilisées par l'interface web.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from cassandra import ConsistencyLevel
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.query import SimpleStatement
from cassandra.util import datetime_from_uuid1

from src import bases
from src.lamport import cle_lamport

TYPES = ["DEPOT", "TRANSIT", "TRI", "ARRIVEE", "LIVRAISON"]


def _s(keyspace=None):
    return bases.cassandra(keyspace)


def _prep_lecture(s, cql):
    """Requête préparée en cohérence ONE (lectures de suivi et d'analyse, voir src/bases.py)."""
    st = s.prepare(cql)
    st.consistency_level = ConsistencyLevel.ONE
    return st


def _en_parallele(s, prep, params, concurrence=8):
    """Exécute en parallèle ; les lectures qui échouent (délai dépassé sous charge) sont rejouées."""
    res = list(execute_concurrent_with_args(s, prep, params, concurrency=concurrence, raise_on_first_error=False))
    for _ in range(3):
        echecs = [k for k, (ok, _) in enumerate(res) if not ok]
        if not echecs:
            break
        for k in echecs:
            try:
                res[k] = (True, s.execute(prep, params[k], timeout=60))
            except Exception as e:  # noqa: BLE001
                res[k] = (False, e)
    return res


# ---------------------------------------------------------------- outils
def date_reference(keyspace=None):
    """Date de référence de la simulation (table meta), sinon maintenant (UTC)."""
    r = _s(keyspace).execute("SELECT valeur FROM meta WHERE cle = 'date_reference'",
                             execution_profile=bases.PROFIL_SUIVI).one()
    return datetime.fromisoformat(r.valeur) if r else datetime.utcnow()


def agences(actives=True):
    filtre = "WHERE a.active " if actives else ""
    return bases.cypher(f"MATCH (a:Agence) {filtre}RETURN a.code AS code, a.nom AS nom, "
                        "a.region AS region, a.hub AS hub ORDER BY code")


def hubs():
    return [a for a in agences() if a["hub"]]


# ---------------------------------------------------------------- Q1, Q6 : suivi d'un colis
def historique(numero, keyspace=None):
    """Q1 : événements du colis (une partition), dans l'ordre de réception puis de Lamport."""
    lignes = list(_s(keyspace).execute(
        "SELECT event_id, type_evenement, agence_code, terminal_id, horodatage_terminal, lamport "
        "FROM evenements_par_colis WHERE numero_suivi = %s", [numero],
        execution_profile=bases.PROFIL_SUIVI))
    evts = [{"type": r.type_evenement, "agence": r.agence_code, "terminal": r.terminal_id,
             "heure_terminal": r.horodatage_terminal, "recu": datetime_from_uuid1(r.event_id),
             "lamport": r.lamport} for r in lignes]
    return {"reception": evts, "lamport": sorted(evts, key=lambda e: cle_lamport(e["lamport"], e["terminal"]))}


def statut(numero, keyspace=None):
    """Q6 (suivi public, F3) : état courant d'un colis."""
    r = _s(keyspace).execute("SELECT * FROM colis_statut WHERE numero_suivi = %s", [numero],
                             execution_profile=bases.PROFIL_SUIVI).one()
    return r._asdict() if r else None


# ---------------------------------------------------------------- Q2, Q7, Q9 : activité d'une agence
def colis_du_jour(agence, jour, type_evenement, keyspace=None):
    """Q2 (ARRIVEE) / Q7 (DEPOT) : colis d'un type d'événement dans une agence, un jour donné."""
    if isinstance(jour, str):
        jour = date.fromisoformat(jour)
    lignes = _s(keyspace).execute(
        "SELECT event_id, numero_suivi FROM evenements_par_agence_jour "
        "WHERE agence_code = %s AND jour = %s AND type_evenement = %s",
        [agence, jour, type_evenement], execution_profile=bases.PROFIL_SUIVI)
    return [{"numero": r.numero_suivi, "recu": datetime_from_uuid1(r.event_id)} for r in lignes]


def activite(agence, fin, nb_jours=7, keyspace=None):
    """Q9 : nombre d'événements par jour et par type, sur nb_jours jusqu'à `fin`."""
    if isinstance(fin, str):
        fin = date.fromisoformat(fin)
    s = _s(keyspace)
    prep = _prep_lecture(s, "SELECT type_evenement FROM evenements_par_agence_jour WHERE agence_code = ? AND jour = ?")
    jours = [fin - timedelta(days=k) for k in range(nb_jours - 1, -1, -1)]
    res = _en_parallele(s, prep, [(agence, j) for j in jours])
    tableau = []
    for j, (ok, lignes) in zip(jours, res):
        c = Counter(r.type_evenement for r in lignes) if ok else Counter()
        tableau.append({"jour": j.isoformat(), **{t: c.get(t, 0) for t in TYPES}})
    return tableau


# ---------------------------------------------------------------- Q3, Q8 : graphe (Neo4j)
def itineraire(depart, arrivee):
    """Q3 : plus court chemin pondéré par la durée (Dijkstra exécuté DANS Neo4j par APOC).
    apoc.algo.dijkstra parcourt les liaisons dans les deux sens (type sans direction)."""
    r = bases.cypher(
        "MATCH (s:Agence {code: $dep}), (t:Agence {code: $arr}) "
        "CALL apoc.algo.dijkstra(s, t, 'LIAISON', 'duree_h') YIELD path, weight "
        "RETURN [n IN nodes(path) | n.code] AS chemin, weight AS duree, "
        "reduce(km = 0.0, l IN relationships(path) | km + l.distance_km) AS km",
        dep=depart, arr=arrivee)
    return r[0] if r else None


def voisines(agence):
    """Q8 : agences reliées directement, avec la durée de la liaison (SIMULÉE)."""
    return bases.cypher(
        "MATCH (a:Agence {code: $code})-[l:LIAISON]-(b:Agence) WHERE b.active "
        "RETURN b.code AS code, b.nom AS nom, b.region AS region, l.type AS type, "
        "l.duree_h AS duree_h, l.distance_km AS distance_km ORDER BY duree_h, code", code=agence)


# ---------------------------------------------------------------- Q4, Q5
def colis_en_souffrance(seuil_heures=72, reference=None, limite=None, keyspace=None):
    """Q4 (F4) : colis non livrés sans scan depuis plus de `seuil_heures` à la date de référence.
    Une lecture de partition par agence (table colis_non_livres, partitionnée par agence)."""
    reference = reference or date_reference(keyspace)
    limite_t = reference - timedelta(hours=seuil_heures)
    s = _s(keyspace)
    prep = _prep_lecture(s, "SELECT agence_code, dernier_event_at, numero_suivi, statut FROM colis_non_livres "
                            "WHERE agence_code = ? AND dernier_event_at < ?")
    codes = [a["code"] for a in agences(actives=False)]
    res = _en_parallele(s, prep, [(c, limite_t) for c in codes])
    lignes = []
    for ok, rows in res:
        if ok:
            lignes += [{"numero": r.numero_suivi, "agence": r.agence_code, "statut": r.statut,
                        "dernier_scan": r.dernier_event_at,
                        "heures_sans_scan": round((reference - r.dernier_event_at).total_seconds() / 3600, 1)}
                       for r in rows]
    lignes.sort(key=lambda x: x["dernier_scan"])
    return {"reference": reference, "seuil_heures": seuil_heures, "total": len(lignes),
            "colis": lignes[:limite] if limite else lignes}


def charge_transit(hub_codes, jours, keyspace=None):
    """Nombre de scans TRANSIT + TRI par (hub, jour) : flux de colis qui traversent le hub."""
    s = _s(keyspace)
    prep = _prep_lecture(s, "SELECT count(*) AS n FROM evenements_par_agence_jour "
                            "WHERE agence_code = ? AND jour = ? AND type_evenement IN ('TRANSIT', 'TRI')")
    cles = [(h, j) for h in hub_codes for j in jours]
    res = _en_parallele(s, prep, cles)
    return {cle: (rows.one().n if ok else 0) for cle, (ok, rows) in zip(cles, res)}


FACTEUR_SATURATION = 1.5


def agences_saturees(jour, facteur=FACTEUR_SATURATION, keyspace=None):
    """Q5 : agences de transit (hubs) saturées le jour `jour`.

    Définition retenue : un hub est saturé ce jour-là si le nombre de colis qu'il traite
    en transit (scans TRANSIT + TRI) dépasse `facteur` fois la moyenne des hubs le même jour.
    Justification : le flux d'un hub dépend de sa position dans le réseau (centralité, A3) ;
    un hub qui absorbe 1,5 fois le flux moyen devient le goulot d'étranglement des trajets.
    Indicateur complémentaire : stock de colis non livrés dont le dernier scan est dans ce hub."""
    if isinstance(jour, str):
        jour = date.fromisoformat(jour)
    liste = hubs()
    charges = charge_transit([h["code"] for h in liste], [jour], keyspace)
    s = _s(keyspace)
    prep = _prep_lecture(s, "SELECT count(*) AS n FROM colis_non_livres WHERE agence_code = ?")
    stocks = _en_parallele(s, prep, [(h["code"],) for h in liste])
    moyenne = sum(charges.values()) / max(len(liste), 1)
    lignes = []
    for h, (ok, rows) in zip(liste, stocks):
        c = charges[(h["code"], jour)]
        lignes.append({"code": h["code"], "region": h["region"], "transit": c,
                       "ratio": round(c / moyenne, 2) if moyenne else 0.0,
                       "stock_non_livres": rows.one().n if ok else None,
                       "saturee": moyenne > 0 and c > facteur * moyenne})
    lignes.sort(key=lambda x: -x["transit"])
    return {"jour": jour.isoformat(), "moyenne": round(moyenne, 1), "facteur": facteur, "hubs": lignes}


# ---------------------------------------------------------------- traitements analytiques
def parcourir_colis(keyspace=None, max_colis=None):
    """Parcourt evenements_par_colis partition par partition (ordre des jetons) et
    renvoie, colis par colis, la liste de ses événements (phase « map » des traitements)."""
    req = SimpleStatement("SELECT numero_suivi, event_id, type_evenement, agence_code, terminal_id, "
                          "horodatage_terminal, lamport, rang_reel FROM evenements_par_colis", fetch_size=5000)
    courant, evts, n = None, [], 0
    for r in _s(keyspace).execute(req, execution_profile=bases.PROFIL_ANALYSE):
        if r.numero_suivi != courant:
            if courant is not None:
                yield courant, evts
                n += 1
                if max_colis and n >= max_colis:
                    return
            courant, evts = r.numero_suivi, []
        evts.append(r)
    if courant is not None:
        yield courant, evts


def delai_par_liaison(max_colis=None, keyspace=None):
    """A1 : délai moyen et médian par liaison (map-reduce).
    map : pour chaque colis, ses événements triés par Lamport donnent les tronçons
          agence A -> agence B et leur durée (heures de réception au serveur) ;
    reduce : regroupement par liaison, moyenne et médiane.
    La médiane résiste aux scans transmis en retard (5 % des scans, SIMULÉ)."""
    durees = defaultdict(list)
    nb = 0
    for _, evts in parcourir_colis(keyspace, max_colis):
        nb += 1
        evts = sorted(evts, key=lambda e: cle_lamport(e.lamport, e.terminal_id))
        for a, b in zip(evts, evts[1:]):
            if a.agence_code != b.agence_code:
                h = (datetime_from_uuid1(b.event_id) - datetime_from_uuid1(a.event_id)).total_seconds() / 3600
                durees[tuple(sorted((a.agence_code, b.agence_code)))].append(h)
    theorie = {tuple(sorted((r["a"], r["b"]))): r["d"] for r in bases.cypher(
        "MATCH (a:Agence)-[l:LIAISON]->(b:Agence) RETURN a.code AS a, b.code AS b, l.duree_h AS d")}
    lignes = []
    for (a, b), v in durees.items():
        v.sort()
        lignes.append({"liaison": f"{a} – {b}", "passages": len(v), "moyenne_h": round(sum(v) / len(v), 2),
                       "mediane_h": round(v[len(v) // 2], 2), "duree_reseau_h": theorie.get((a, b))})
    lignes.sort(key=lambda x: -x["passages"])
    return {"colis_examines": nb, "liaisons": lignes}


def livraison_48h(keyspace=None):
    """A2 : taux de livraison en moins de 48 h sur TOUS les colis (parcours de colis_statut),
    et répartition des colis par statut courant."""
    reference = date_reference(keyspace)
    req = SimpleStatement("SELECT statut, livre, depose_le, dernier_event_at FROM colis_statut", fetch_size=5000)
    total = livres = moins_48 = eligibles = eligibles_48 = 0
    par_statut = Counter()
    for r in _s(keyspace).execute(req, execution_profile=bases.PROFIL_ANALYSE):
        total += 1
        par_statut[r.statut] += 1
        delai = ((r.dernier_event_at - r.depose_le).total_seconds() / 3600
                 if r.livre and r.depose_le and r.dernier_event_at else None)
        if r.livre:
            livres += 1
            moins_48 += delai is not None and delai < 48
        # colis déposés plus de 48 h avant la référence : ils ont tous eu 48 h pour arriver
        if r.depose_le and r.depose_le <= reference - timedelta(hours=48):
            eligibles += 1
            eligibles_48 += bool(r.livre and delai is not None and delai < 48)
    return {"reference": reference, "colis": total, "livres": livres,
            "taux_livres_en_moins_de_48h": round(100 * moins_48 / livres, 2) if livres else None,
            "colis_deposes_avant_reference_moins_48h": eligibles,
            "taux_global_moins_de_48h": round(100 * eligibles_48 / eligibles, 2) if eligibles else None,
            "par_statut": dict(par_statut)}


def centralite():
    """A3 : agences les plus centrales, en Cypher + APOC (sans GDS).
    - intermédiarité : nombre de plus courts chemins pondérés (Dijkstra, toutes les paires)
      qui passent PAR l'agence (extrémités exclues) ;
    - degré : nombre de liaisons ;
    - proximité : durée moyenne (h) pour joindre toutes les autres agences."""
    passages = {r["code"]: r["n"] for r in bases.cypher(
        "MATCH (s:Agence), (t:Agence) WHERE s.active AND t.active AND s.code < t.code "
        "CALL apoc.algo.dijkstra(s, t, 'LIAISON', 'duree_h') YIELD path "
        "UNWIND nodes(path)[1..-1] AS m RETURN m.code AS code, count(*) AS n")}
    proximite = {r["code"]: r["moy"] for r in bases.cypher(
        "MATCH (s:Agence), (t:Agence) WHERE s.active AND t.active AND s <> t "
        "CALL apoc.algo.dijkstra(s, t, 'LIAISON', 'duree_h') YIELD weight "
        "RETURN s.code AS code, avg(weight) AS moy")}
    lignes = bases.cypher("MATCH (a:Agence) WHERE a.active OPTIONAL MATCH (a)-[l:LIAISON]-() "
                          "RETURN a.code AS code, a.region AS region, a.hub AS hub, count(l) AS degre")
    for l in lignes:
        l["intermediarite"] = passages.get(l["code"], 0)
        l["proximite_h"] = round(proximite.get(l["code"], 0.0), 2)
    lignes.sort(key=lambda x: (-x["intermediarite"], x["proximite_h"]))
    return lignes


def saturation_periode(debut, fin, facteur=FACTEUR_SATURATION, keyspace=None):
    """A4 : pour chaque hub, nombre de jours saturés (définition de Q5) sur la période."""
    if isinstance(debut, str):
        debut, fin = date.fromisoformat(debut), date.fromisoformat(fin)
    jours = [debut + timedelta(days=k) for k in range((fin - debut).days + 1)]
    liste = hubs()
    charges = charge_transit([h["code"] for h in liste], jours, keyspace)
    resultat = {h["code"]: {"code": h["code"], "region": h["region"], "jours_satures": 0, "transit_total": 0}
                for h in liste}
    for j in jours:
        valeurs = {h["code"]: charges[(h["code"], j)] for h in liste}
        moyenne = sum(valeurs.values()) / len(valeurs)
        for code, c in valeurs.items():
            resultat[code]["transit_total"] += c
            resultat[code]["jours_satures"] += moyenne > 0 and c > facteur * moyenne
    lignes = sorted(resultat.values(), key=lambda x: -x["transit_total"])
    for l in lignes:
        l["transit_moyen_par_jour"] = round(l["transit_total"] / len(jours), 1)
    return {"debut": debut.isoformat(), "fin": fin.isoformat(), "jours": len(jours), "hubs": lignes}

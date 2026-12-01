# core/donnees.py : accès aux deux bases (Cassandra et Neo4j) et calculs
# Les pages (views.py) appellent ces fonctions et ne parlent jamais
# directement aux bases.

import heapq
import json
import math
import re
import secrets
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.query import BatchStatement, SimpleStatement
from cassandra.util import uuid_from_time
from neo4j import GraphDatabase

# ---------------------------------------------------------------
# 1. CONNEXIONS
# ---------------------------------------------------------------
NEO4J_URI = "bolt://127.0.0.1:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "password123"      # même mot de passe que docker-compose.yml

_session = None
_driver = None


def cassandra():
    """Connexion Cassandra ouverte une seule fois puis réutilisée."""
    global _session
    if _session is None:
        cluster = Cluster(
           ["127.0.0.1", "127.0.0.2", "127.0.0.3"], port=9042,
            protocol_version=5,
            connect_timeout=60,
            control_connection_timeout=60,
            schema_metadata_enabled=False,
            token_metadata_enabled=False,
        )
        _session = cluster.connect("colisexpress")
    return _session


def neo4j_driver():
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(NEO4J_URI,
                                       auth=(NEO4J_USER, NEO4J_PASSWORD))
    return _driver


# ---------------------------------------------------------------
# 2. NEO4J : agences et routes (gardées en mémoire après la 1re lecture)
# ---------------------------------------------------------------
_agences = None
_liaisons = None


def agences():
    """Les 50 agences, triées par code."""
    global _agences
    if _agences is None:
        try:
            with neo4j_driver().session() as s:
                res = s.run(
                    "MATCH (a:Agence) "
                    "RETURN a.code AS code, a.nom AS nom, a.region AS region, "
                    "a.hub AS hub, a.rang AS rang, a.taille AS taille, "
                    "a.active AS active ORDER BY code")
                liste = [r.data() for r in res]
        except Exception:
            return []                    # Neo4j éteint : on n'enregistre rien
        for a in liste:
            a['nom'] = a['nom'] or a['code']
            a['region'] = a['region'] or '—'
            a['hub'] = bool(a['hub'])
            a['active'] = True if a['active'] is None else bool(a['active'])
        _agences = liste
    return _agences


def agence_par_code():
    return {a['code']: a for a in agences()}


def nom_agence(code):
    a = agence_par_code().get(code)
    return a['nom'] if a else (code or '—')


def liaisons():
    """Les routes : [{a, b, type, duree, km}] (92 routes)."""
    global _liaisons
    if _liaisons is None:
        try:
            with neo4j_driver().session() as s:
                res = s.run(
                    "MATCH (a:Agence)-[l:LIAISON]->(b:Agence) "
                    "RETURN a.code AS a, b.code AS b, l.type AS type, "
                    "l.duree_h AS duree, l.distance_km AS km")
                liste = [r.data() for r in res]
        except Exception:
            return []
        for l in liste:
            l['duree'] = float(l['duree'] or 0)
            l['km'] = float(l['km'] or 0)
        _liaisons = liste
    return _liaisons


def voisines(code):
    """Agences reliées directement à `code`, avec durée et distance."""
    par = agence_par_code()
    vues, res = set(), []
    for l in liaisons():
        autre = l['b'] if l['a'] == code else l['a'] if l['b'] == code else None
        if autre and autre not in vues:
            vues.add(autre)
            res.append({'code': autre,
                        'nom': par.get(autre, {}).get('nom', autre),
                        'region': par.get(autre, {}).get('region', '—'),
                        'type': l['type'], 'duree': l['duree'], 'km': l['km']})
    return sorted(res, key=lambda v: v['duree'])


def plus_court_chemin(depart, arrivee):
    """Dijkstra sur la durée (duree_h). Les routes vont dans les deux sens."""
    graphe = defaultdict(list)
    for l in liaisons():
        graphe[l['a']].append((l['b'], l['duree'], l['km']))
        graphe[l['b']].append((l['a'], l['duree'], l['km']))
    dist = {depart: 0.0}
    prec = {}
    file = [(0.0, depart)]
    while file:
        dd, u = heapq.heappop(file)
        if u == arrivee:
            break
        if dd > dist.get(u, math.inf):
            continue
        for v, w, km in graphe[u]:
            nd = dd + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prec[v] = (u, km)
                heapq.heappush(file, (nd, v))
    if arrivee not in dist:
        return None
    chemin, km_total = [arrivee], 0.0
    while chemin[-1] != depart:
        u, km = prec[chemin[-1]]
        km_total += km
        chemin.append(u)
    chemin.reverse()
    return {'chemin': chemin, 'duree': dist[arrivee], 'km': km_total}


# Position approximative de chaque région sur la carte (0-100, nord en haut)
POSITIONS_REGIONS = {
    'Extreme-Nord': (60, 9), 'Nord': (58, 27), 'Adamaoua': (55, 46),
    'Nord-Ouest': (26, 48), 'Ouest': (30, 62), 'Sud-Ouest': (11, 66),
    'Littoral': (22, 79), 'Centre': (46, 70), 'Est': (82, 66), 'Sud': (52, 91),
}


def disposition_reseau():
    """Calcule la carte : le hub au centre de chaque région, les autres
    agences en cercle autour. Renvoie (noeuds, traits, regions)."""
    par_region = defaultdict(list)
    for a in agences():
        par_region[a['region']].append(a)
    pos, regions = {}, []
    for region, lst in par_region.items():
        cx, cy = POSITIONS_REGIONS.get(region, (50, 50))
        hub = next((a for a in lst if a['hub']), lst[0])
        autres = sorted([a for a in lst if a is not hub],
                        key=lambda a: a['rang'] or 0)
        rayon = 5.2 if len(autres) <= 5 else 6.2
        pos[hub['code']] = (cx, cy)
        for i, a in enumerate(autres):
            ang = -math.pi / 2 + 2 * math.pi * i / max(len(autres), 1)
            pos[a['code']] = (cx + rayon * math.cos(ang),
                              cy + rayon * math.sin(ang))
        regions.append({'nom': region, 'x': f"{cx:.1f}",
                        'y': f"{cy - rayon - 2.2:.1f}", 'n': len(lst)})
    noeuds = []
    for a in agences():
        x, y = pos.get(a['code'], (50, 50))
        noeuds.append({'code': a['code'], 'nom': a['nom'], 'region': a['region'],
                       'hub': a['hub'], 'x': f"{x:.1f}", 'y': f"{y:.1f}"})
    traits = []
    for l in liaisons():
        if l['a'] in pos and l['b'] in pos:
            traits.append({'x1': f"{pos[l['a']][0]:.1f}", 'y1': f"{pos[l['a']][1]:.1f}",
                           'x2': f"{pos[l['b']][0]:.1f}", 'y2': f"{pos[l['b']][1]:.1f}",
                           'corridor': l['type'] == 'corridor',
                           'info': f"{l['a']} - {l['b']} : {l['duree']:g} h"})
    return noeuds, traits, sorted(regions, key=lambda r: r['nom'])


# ---------------------------------------------------------------
# 3. CASSANDRA : statistiques globales (calculées une fois, puis gardées)
# ---------------------------------------------------------------
# Compter 500 000 colis prend 10 à 30 s. On le fait UNE fois, on garde le
# résultat dans stats_cache.json (6 h), et toutes les pages le réutilisent.
FICHIER_CACHE = Path(__file__).resolve().parents[1] / "stats_cache.json"
DUREE_CACHE = 6 * 3600
TRANCHES = [("0 à 12 h", 0, 12), ("12 à 24 h", 12, 24), ("24 à 36 h", 24, 36),
            ("36 à 48 h", 36, 48), ("48 h et plus", 48, 10 ** 9)]


def calculer_stats():
    s = cassandra()
    req = SimpleStatement(
        "SELECT numero_suivi, statut, dernier_event_at, dernier_agence, livre "
        "FROM colis_statut", fetch_size=5000)
    seuil = datetime.utcnow() - timedelta(hours=72)
    total = livres = souffrance = 0
    par_statut = defaultdict(int)
    par_jour = defaultdict(int)
    par_agence = defaultdict(lambda: {'livres': 0, 'non_livres': 0})
    non_livres = defaultdict(list)
    echantillon = []
    jour_max = None
    for r in s.execute(req, timeout=600):
        total += 1
        par_statut[r.statut] += 1
        ag = r.dernier_agence or '?'
        quand = r.dernier_event_at
        if quand is not None:
            j = quand.date()
            if jour_max is None or j > jour_max:
                jour_max = j
        if r.livre:
            livres += 1
            par_agence[ag]['livres'] += 1
            if quand is not None:
                par_jour[quand.date().isoformat()] += 1
            if len(echantillon) < 400:
                echantillon.append(r.numero_suivi)
        else:
            par_agence[ag]['non_livres'] += 1
            non_livres[ag].append((quand, r.numero_suivi, r.statut))
            if quand is not None and quand < seuil:
                souffrance += 1

    # les 10 colis non livrés les plus anciens de chaque agence
    plus_anciens = {}
    for ag, lst in non_livres.items():
        lst.sort(key=lambda t: t[0] or datetime.min)
        plus_anciens[ag] = [[n, st, q.strftime('%d/%m/%Y %H:%M') if q else '—']
                            for q, n, st in lst[:10]]

    # délai moyen dépôt -> livraison, mesuré sur 400 colis livrés
    prep = s.prepare("SELECT type_evenement, horodatage_terminal "
                     "FROM evenements_par_colis WHERE numero_suivi = ?")
    reponses = execute_concurrent_with_args(
        s, prep, [(n,) for n in echantillon], concurrency=50,
        raise_on_first_error=False)
    delais = []
    for ok, rows in reponses:
        if not ok:
            continue
        t = {e.type_evenement: e.horodatage_terminal for e in rows}
        if 'DEPOT' in t and 'LIVRAISON' in t:
            h = (t['LIVRAISON'] - t['DEPOT']).total_seconds() / 3600
            if h >= 0:
                delais.append(h)
    tranches = [sum(1 for h in delais if lo <= h < hi) for _, lo, hi in TRANCHES]

    return {
        'calcule_le': datetime.now().strftime('%d/%m/%Y %H:%M'),
        'calcule_ts': datetime.now().timestamp(),
        'total': total, 'livres': livres, 'non_livres': total - livres,
        'souffrance': souffrance,
        'par_statut': dict(par_statut),
        'livres_par_jour': dict(par_jour),
        'jour_max': jour_max.isoformat() if jour_max else None,
        'par_agence': dict(par_agence),
        'non_livres_agence': plus_anciens,
        'delai_moyen': (sum(delais) / len(delais)) if delais else None,
        'delai_n': len(delais),
        'delai_tranches': tranches,
    }


def get_stats(forcer=False):
    if not forcer and FICHIER_CACHE.exists():
        try:
            st = json.loads(FICHIER_CACHE.read_text(encoding='utf-8'))
            if datetime.now().timestamp() - st.get('calcule_ts', 0) < DUREE_CACHE:
                return st
        except (OSError, ValueError):
            pass
    st = calculer_stats()
    try:
        FICHIER_CACHE.write_text(json.dumps(st), encoding='utf-8')
    except OSError:
        pass
    return st


# ---------------------------------------------------------------
# 4. CASSANDRA : activité d'une agence (table evenements_par_agence_jour)
# ---------------------------------------------------------------
def activite_agence(code, jour_max, nb_jours=30):
    """Événements traités par l'agence, jour par jour, sur nb_jours jours
    qui se terminent au dernier jour de données."""
    s = cassandra()
    prep = s.prepare("SELECT type_evenement FROM evenements_par_agence_jour "
                     "WHERE agence_code = ? AND jour = ?")
    fin = date.fromisoformat(jour_max) if jour_max else date.today()
    jours = [fin - timedelta(days=i) for i in range(nb_jours - 1, -1, -1)]
    reponses = execute_concurrent_with_args(
        s, prep, [(code, j) for j in jours], concurrency=30,
        raise_on_first_error=False)
    par_jour, par_type = [], defaultdict(int)
    for j, (ok, rows) in zip(jours, reponses):
        n = 0
        if ok:
            for r in rows:
                par_type[r.type_evenement] += 1
                n += 1
        par_jour.append((j.strftime('%d/%m'), n))
    return par_jour, dict(par_type)


# ---------------------------------------------------------------
# 5. CASSANDRA : ajouter et supprimer un colis
# ---------------------------------------------------------------
# Un colis vit dans 4 tables (voir cassandra_schema.cql et remplir_q4.py) :
#   colis_statut                 1 ligne  : l'état actuel
#   evenements_par_colis         1 ligne par événement (historique)
#   evenements_par_agence_jour   1 ligne par événement (vue par agence)
#   colis_non_livres             1 ligne tant que le colis n'est pas livré
# Ajouter ou supprimer un colis = écrire dans les 4 tables, en un seul BATCH.
FORMAT_NUMERO = re.compile(r"^CX-\d{7}$")
DERIVE_MAX = 300          # secondes : l'horloge d'un terminal dérive de 5 min au plus
_prep = {}


class NumeroExiste(Exception):
    """Ce numéro de suivi est déjà utilisé."""


def _preparer(cql):
    """Prépare une requête CQL une seule fois puis la réutilise."""
    if cql not in _prep:
        _prep[cql] = cassandra().prepare(cql)
    return _prep[cql]


def _maintenant():
    """Heure UTC sans fuseau, comme le font les timestamps lus dans Cassandra."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _numero_au_hasard():
    return f"CX-{5_000_000 + secrets.randbelow(5_000_000)}"   # CX-5000000 ... CX-9999999


def ajouter_colis(agence_code, numero=None):
    """Enregistre un nouveau colis déposé à l'agence `agence_code`.
    Sans `numero`, un numéro libre est généré. Renvoie le numéro.
    Lève NumeroExiste si le numéro demandé est déjà pris."""
    s = cassandra()
    maintenant = _maintenant()
    essais = [numero] if numero else [_numero_au_hasard() for _ in range(10)]
    retenu = None
    for n in essais:
        # IF NOT EXISTS : Cassandra réserve le numéro, même si 2 personnes
        # ajoutent un colis au même instant.
        r = s.execute(
            "INSERT INTO colis_statut (numero_suivi, statut, dernier_event_at, "
            "dernier_agence, livre) VALUES (%s, 'DEPOT', %s, %s, false) IF NOT EXISTS",
            [n, maintenant, agence_code], timeout=30)
        if r.was_applied:
            retenu = n
            break
    if retenu is None:
        raise NumeroExiste(numero or "numéro")

    event_id = uuid_from_time(maintenant)
    lot = BatchStatement()
    lot.add(_preparer(
        "INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, "
        "agence_code, terminal_id, horodatage_terminal, lamport) VALUES (?,?,?,?,?,?,?)"),
        (retenu, event_id, 'DEPOT', agence_code, f"WEB-{agence_code}", maintenant, 1))
    lot.add(_preparer(
        "INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, "
        "event_id, numero_suivi) VALUES (?,?,?,?,?)"),
        (agence_code, maintenant.date(), 'DEPOT', event_id, retenu))
    lot.add(_preparer(
        "INSERT INTO colis_non_livres (groupe, dernier_event_at, numero_suivi, "
        "statut, dernier_agence) VALUES (0, ?, ?, ?, ?)"),
        (maintenant, retenu, 'DEPOT', agence_code))
    try:
        s.execute(lot, timeout=30)
    except Exception:
        s.execute("DELETE FROM colis_statut WHERE numero_suivi = %s", [retenu])
        raise
    ajuster_stats(1, 'DEPOT', agence_code, False)      # le tableau de bord monte de 1
    return retenu


def agence_de_depot(numero):
    """Code de l'agence où le colis a été déposé (1er événement), ou None."""
    rows = list(cassandra().execute(
        "SELECT type_evenement, agence_code, lamport FROM evenements_par_colis "
        "WHERE numero_suivi = %s", [numero]))
    if not rows:
        return None
    depots = [r for r in rows if r.type_evenement == 'DEPOT'] or rows
    return min(depots, key=lambda r: r.lamport or 0).agence_code


def supprimer_colis(numero):
    """Efface le colis de toutes les tables. Renvoie False s'il n'existe pas."""
    s = cassandra()
    st = s.execute("SELECT numero_suivi, statut, dernier_agence, dernier_event_at, livre "
                   "FROM colis_statut "
                   "WHERE numero_suivi = %s", [numero]).one()
    if st is None:
        return False
    evts = list(s.execute(
        "SELECT event_id, type_evenement, agence_code, horodatage_terminal "
        "FROM evenements_par_colis WHERE numero_suivi = %s", [numero]))

    lot = BatchStatement()
    del_ag = _preparer("DELETE FROM evenements_par_agence_jour WHERE agence_code = ? "
                       "AND jour = ? AND type_evenement = ? AND event_id = ?")
    for e in evts:
        h = e.horodatage_terminal
        if h is None:
            continue
        # Le jour a été calculé avec l'heure VRAIE ; l'heure du terminal dérive
        # de 5 min au plus : on essaie donc les jours possibles (1, ou 2 vers minuit).
        jours = {(h - timedelta(seconds=DERIVE_MAX)).date(),
                 (h + timedelta(seconds=DERIVE_MAX)).date()}
        for j in jours:
            lot.add(del_ag, (e.agence_code, j, e.type_evenement, e.event_id))
    if not st.livre and st.dernier_event_at is not None:
        lot.add(_preparer("DELETE FROM colis_non_livres WHERE groupe = 0 "
                          "AND dernier_event_at = ? AND numero_suivi = ?"),
                (st.dernier_event_at, numero))
    lot.add(_preparer("DELETE FROM evenements_par_colis WHERE numero_suivi = ?"), (numero,))
    lot.add(_preparer("DELETE FROM colis_statut WHERE numero_suivi = ?"), (numero,))
    s.execute(lot, timeout=60)
    ajuster_stats(-1, st.statut, st.dernier_agence, st.livre)   # le tableau de bord baisse de 1
    return True


def colis_deposes(agence_code, fin, limite=50, nb_jours=90):
    """Les `limite` derniers colis déposés dans l'agence (les plus récents d'abord).
    On remonte jour par jour depuis `fin` et on s'arrête dès qu'on en a assez.
    Renvoie une liste de lignes de la table colis_statut."""
    s = cassandra()
    prep = _preparer("SELECT event_id, numero_suivi FROM evenements_par_agence_jour "
                     "WHERE agence_code = ? AND jour = ? AND type_evenement = 'DEPOT'")
    numeros = []
    for i in range(nb_jours):
        rows = list(s.execute(prep, (agence_code, fin - timedelta(days=i))))
        rows.sort(key=lambda r: r.event_id.time, reverse=True)
        numeros += [r.numero_suivi for r in rows]
        if len(numeros) >= limite:
            break
    numeros = numeros[:limite]
    prep_st = _preparer("SELECT * FROM colis_statut WHERE numero_suivi = ?")
    reponses = execute_concurrent_with_args(
        s, prep_st, [(n,) for n in numeros], concurrency=20,
        raise_on_first_error=False)
    lignes = []
    for ok, rows in reponses:
        r = rows.one() if ok else None
        if r is not None:                    # absent = supprimé entre-temps
            lignes.append(r)
    return lignes


# ---------------------------------------------------------------
# 6. Les chiffres du tableau de bord suivent les ajouts / suppressions
# ---------------------------------------------------------------
def ajuster_stats(delta, statut, agence, livre):
    """delta = +1 (colis ajouté) ou -1 (colis enlevé). Corrige stats_cache.json
    sans tout recompter. Le bouton « Actualiser » refait le calcul exact."""
    try:
        st = json.loads(FICHIER_CACHE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return                                  # pas de cache : il sera recalculé
    cle = 'livres' if livre else 'non_livres'
    st['total'] = max(0, st['total'] + delta)
    st[cle] = max(0, st[cle] + delta)
    st['par_statut'][statut] = max(0, st['par_statut'].get(statut, 0) + delta)
    ag = st['par_agence'].setdefault(agence, {'livres': 0, 'non_livres': 0})
    ag[cle] = max(0, ag[cle] + delta)
    try:
        FICHIER_CACHE.write_text(json.dumps(st), encoding='utf-8')
    except OSError:
        pass


# ---------------------------------------------------------------
# 7. Changer le statut d'un colis (Déposé / En transit / Arrivé / Livré)
# ---------------------------------------------------------------
STATUTS = ['DEPOT', 'TRANSIT', 'ARRIVEE', 'LIVRAISON']


def changer_statut(numero, nouveau, agence_code=''):
    """Ajoute un événement et met à jour l'état du colis. False si le colis n'existe pas.
    `agence_code` vide (siège) : on garde l'agence actuelle du colis."""
    s = cassandra()
    st = s.execute("SELECT * FROM colis_statut WHERE numero_suivi = %s", [numero]).one()
    if st is None:
        return False
    agence_code = agence_code or st.dernier_agence
    lamports = [e.lamport or 0 for e in s.execute(
        "SELECT lamport FROM evenements_par_colis WHERE numero_suivi = %s", [numero])]
    maintenant = _maintenant()
    event_id = uuid_from_time(maintenant)
    livre = (nouveau == 'LIVRAISON')

    lot = BatchStatement()
    lot.add(_preparer(
        "INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, "
        "agence_code, terminal_id, horodatage_terminal, lamport) VALUES (?,?,?,?,?,?,?)"),
        (numero, event_id, nouveau, agence_code, f"WEB-{agence_code}", maintenant,
         max(lamports, default=0) + 1))
    lot.add(_preparer(
        "INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, "
        "event_id, numero_suivi) VALUES (?,?,?,?,?)"),
        (agence_code, maintenant.date(), nouveau, event_id, numero))
    lot.add(_preparer(
        "UPDATE colis_statut SET statut = ?, dernier_event_at = ?, dernier_agence = ?, "
        "livre = ? WHERE numero_suivi = ?"),
        (nouveau, maintenant, agence_code, livre, numero))
    if not st.livre and st.dernier_event_at is not None:      # on enlève l'ancienne ligne
        lot.add(_preparer("DELETE FROM colis_non_livres WHERE groupe = 0 "
                          "AND dernier_event_at = ? AND numero_suivi = ?"),
                (st.dernier_event_at, numero))
    if not livre:                                             # sauf si le colis est livré
        lot.add(_preparer(
            "INSERT INTO colis_non_livres (groupe, dernier_event_at, numero_suivi, "
            "statut, dernier_agence) VALUES (0, ?, ?, ?, ?)"),
            (maintenant, numero, nouveau, agence_code))
    s.execute(lot, timeout=30)
    ajuster_stats(-1, st.statut, st.dernier_agence, st.livre)   # on retire l'ancien état
    ajuster_stats(1, nouveau, agence_code, livre)               # on ajoute le nouveau
    return True


# ---------------------------------------------------------------
# 8. Ajouter / supprimer une agence (Neo4j) - réservé à Colis Express
# ---------------------------------------------------------------
def ajouter_agence(nom, region):
    """Crée l'agence dans Neo4j et la relie au hub de sa région. Renvoie son code."""
    global _agences, _liaisons
    liste = agences()
    numero = max([int(a['code'][3:]) for a in liste] or [0]) + 1
    code = f"AG-{numero:03d}"
    rang = sum(1 for a in liste if a['region'] == region)
    with neo4j_driver().session() as s:
        s.run("CREATE (a:Agence {code: $code, nom: $nom, region: $region, hub: false, "
              "rang: $rang, taille: $taille, active: true})",
              code=code, nom=nom, region=region, rang=rang, taille=rang + 1)
        s.run("MATCH (h:Agence {region: $region, hub: true}), (a:Agence {code: $code}) "
              "MERGE (h)-[l:LIAISON]->(a) "
              "SET l.type = 'region', l.duree_h = 1.0, l.distance_km = 60.0",
              region=region, code=code)
    _agences = _liaisons = None                 # on relira Neo4j
    return code


def supprimer_agence(code):
    global _agences, _liaisons
    with neo4j_driver().session() as s:
        s.run("MATCH (a:Agence {code: $code}) DETACH DELETE a", code=code)
    _agences = _liaisons = None

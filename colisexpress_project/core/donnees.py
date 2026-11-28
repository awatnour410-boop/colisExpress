# core/donnees.py : accès aux deux bases (Cassandra et Neo4j) et calculs
# Les pages (views.py) appellent ces fonctions et ne parlent jamais
# directement aux bases.

import heapq
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.query import SimpleStatement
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
            ["127.0.0.1"], port=9042,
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

# core/donnees.py : accès aux deux bases (Cassandra et Neo4j) et calculs
# Les pages (views.py) appellent ces fonctions et ne parlent jamais
# directement aux bases.

import json
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from cassandra.concurrent import execute_concurrent_with_args
from cassandra.query import SimpleStatement

from src import bases, requetes, scans

# ---------------------------------------------------------------
# 1. CONNEXIONS : paramètres et mots de passe lus dans .env (src/bases.py)
# ---------------------------------------------------------------


def cassandra():
    """Session Cassandra (rôle applicatif), ouverte une fois puis réutilisée."""
    return bases.cassandra()


def neo4j_driver():
    return bases.neo4j()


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
                    "MATCH (a:Agence) WHERE coalesce(a.active, true) "   # agences fermées exclues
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
    """Q3 : Dijkstra pondéré par la durée, exécuté DANS Neo4j (apoc.algo.dijkstra)."""
    return requetes.itineraire(depart, arrivee)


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
        "SELECT numero_suivi, statut, dernier_event_at, dernier_agence, livre, depose_le "
        "FROM colis_statut", fetch_size=5000)
    # Q4 : 72 h avant la date de référence des données (et non avant « maintenant »)
    seuil = requetes.date_reference() - timedelta(hours=72)
    total = livres = souffrance = 0
    par_statut = defaultdict(int)
    par_jour = defaultdict(int)
    par_agence = defaultdict(lambda: {'livres': 0, 'non_livres': 0})
    non_livres = defaultdict(list)
    delais = []
    jour_max = None
    for r in s.execute(req, execution_profile=bases.PROFIL_ANALYSE):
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
                if r.depose_le is not None:      # délai dépôt -> livraison, sur TOUS les colis livrés
                    delais.append((quand - r.depose_le).total_seconds() / 3600)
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
# 5. CASSANDRA : ajouter et supprimer un colis (écritures dans src/scans.py)
# ---------------------------------------------------------------
# Un colis vit dans 4 tables (voir scripts/schema.cql) :
#   colis_statut                 1 ligne  : l'état actuel et l'étiquette de Lamport
#   evenements_par_colis         1 ligne par événement (historique)
#   evenements_par_agence_jour   1 ligne par événement (vue par agence et par jour)
#   colis_non_livres             1 ligne tant que le colis n'est pas livré (partition = agence)
FORMAT_NUMERO = re.compile(r"^CX-\d{7}$")
NumeroExiste = scans.NumeroExiste


def _preparer(cql):
    return scans._p(cql)


def ajouter_colis(agence_code, numero=None):
    """Dépôt d'un colis (LWT IF NOT EXISTS sur le numéro). Renvoie le numéro."""
    retenu = scans.creer_colis(agence_code, numero)
    ajuster_stats(1, 'DEPOT', agence_code, False)      # le tableau de bord monte de 1
    return retenu


def agence_de_depot(numero):
    """Code de l'agence où le colis a été déposé, ou None."""
    st = cassandra().execute("SELECT agence_depot FROM colis_statut WHERE numero_suivi = %s",
                             [numero], execution_profile=bases.PROFIL_STATUT).one()
    if st is None:
        return None
    if st.agence_depot:
        return st.agence_depot
    rows = list(cassandra().execute(
        "SELECT type_evenement, agence_code, lamport FROM evenements_par_colis "
        "WHERE numero_suivi = %s", [numero]))
    depots = [r for r in rows if r.type_evenement == 'DEPOT'] or rows
    return min(depots, key=lambda r: r.lamport or 0).agence_code if depots else None


def supprimer_colis(numero):
    """Efface le colis de toutes les tables. Renvoie False s'il n'existe pas."""
    st = scans.supprimer_colis(numero)
    if st is None:
        return False
    ajuster_stats(-1, st['statut'], st['dernier_agence'], st['livre'])   # le tableau de bord baisse de 1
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
# 7. Changer le statut d'un colis (nouveau scan, avec LWT : voir src/scans.py)
# ---------------------------------------------------------------
STATUTS = ['DEPOT', 'TRANSIT', 'TRI', 'ARRIVEE', 'LIVRAISON']


def changer_statut(numero, nouveau, agence_code=''):
    """Ajoute un scan et met à jour l'état du colis. False si le colis n'existe pas.
    `agence_code` vide (siège) : on garde l'agence actuelle du colis."""
    avant = cassandra().execute("SELECT statut, dernier_agence, livre FROM colis_statut "
                                "WHERE numero_suivi = %s", [numero],
                                execution_profile=bases.PROFIL_STATUT).one()
    if avant is None:
        return False
    if scans.enregistrer_scan(numero, nouveau, agence_code or None, lwt=True) is None:
        return False
    ajuster_stats(-1, avant.statut, avant.dernier_agence, avant.livre)   # on retire l'ancien état
    ajuster_stats(1, nouveau, agence_code or avant.dernier_agence, nouveau == 'LIVRAISON')
    return True


# ---------------------------------------------------------------
# 8. Ajouter / fermer une agence (Neo4j) - réservé à Colis Express
# ---------------------------------------------------------------
def ajouter_agence(nom, region):
    """Crée l'agence dans Neo4j et la relie au hub de sa région. Renvoie son code.
    Le code vient d'une séquence (nœud :Sequence) : un code n'est JAMAIS réattribué (bug B12)."""
    global _agences, _liaisons
    liste = agences()
    rang = sum(1 for a in liste if a['region'] == region)
    with neo4j_driver().session() as s:
        numero = s.run("MERGE (q:Sequence {nom: 'agence'}) ON CREATE SET q.valeur = 50 "
                       "SET q.valeur = q.valeur + 1 RETURN q.valeur AS v").single()["v"]
        code = f"AG-{numero:03d}"
        s.run("CREATE (a:Agence {code: $code, nom: $nom, region: $region, hub: false, "
              "rang: $rang, taille: $taille, active: true})",
              code=code, nom=nom, region=region, rang=rang, taille=rang + 1)
        s.run("MATCH (h:Agence {region: $region, hub: true}), (a:Agence {code: $code}) "
              "MERGE (h)-[l:LIAISON]->(a) "
              "SET l.type = 'region', l.duree_h = 1.0, l.distance_km = 60.0",   # durée SIMULÉE
              region=region, code=code)
    _agences = _liaisons = None                 # on relira Neo4j
    return code


def supprimer_agence(code):
    """Ferme l'agence : elle reste dans Neo4j (active = false) pour que l'historique des colis
    garde son nom, mais ses liaisons sont retirées (les itinéraires l'évitent)."""
    global _agences, _liaisons
    with neo4j_driver().session() as s:
        s.run("MATCH (a:Agence {code: $code}) SET a.active = false "
              "WITH a OPTIONAL MATCH (a)-[l:LIAISON]-() DELETE l", code=code)
    _agences = _liaisons = None

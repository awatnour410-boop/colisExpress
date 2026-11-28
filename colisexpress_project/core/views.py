# core/views.py : une fonction par page du site.
# Les données viennent de donnees.py (Cassandra pour les colis,
# Neo4j pour les agences et le réseau).

from datetime import date, datetime, timedelta

from cassandra.query import SimpleStatement
from django.http import Http404
from django.shortcuts import redirect, render

def connexion(request):
    return render(request, "core/connexion.html")

from . import donnees as d

# ---------------------------------------------------------------
# OUTILS
# ---------------------------------------------------------------
LIBELLES = {                       # statut Cassandra -> (texte, couleur, étape)
    'DEPOT': ('Déposé', 'orange', 1),
    'TRANSIT': ('En transit', 'bleu', 2),
    'ARRIVEE': ('Arrivé en agence', 'violet', 3),
    'LIVRAISON': ('Livré', 'vert', 4),
}
ETAPES = [('DEPOT', 'Dépôt'), ('TRANSIT', 'Transit'),
          ('ARRIVEE', 'Arrivée'), ('LIVRAISON', 'Livraison')]
FILTRES = [('tous', 'Tous les statuts'), ('DEPOT', 'Déposé'),
           ('TRANSIT', 'En transit'), ('ARRIVEE', 'Arrivé en agence'),
           ('LIVRAISON', 'Livré'), ('souffrance', 'En souffrance (> 72 h)')]
PAR_PAGE = 20


def fmt(n):
    """500000 -> '500 000'"""
    return f"{int(n):,}".replace(",", "\u202f")


def pct(a, b):
    return 100 * a / b if b else 0


def heure(dt):
    return dt.strftime('%d/%m/%Y %H:%M') if dt else '—'


def duree_texte(h):
    m = round(h * 60)
    return f"{m // 60} h {m % 60:02d} min"


def courbe(points, largeur=600, hauteur=190):
    """points = [(étiquette, valeur)]. Prépare le dessin SVG d'une courbe.
    Tout est en texte pour éviter les virgules décimales du français."""
    if not points:
        return None
    vmax = max(v for _, v in points) or 1
    mg, md, mh, mb = 44, 12, 12, 26
    w, h = largeur - mg - md, hauteur - mh - mb
    n = len(points)
    pts = []
    for i, (lab, v) in enumerate(points):
        x = mg + (w * i / (n - 1) if n > 1 else w / 2)
        y = mh + h - h * v / vmax
        pts.append({'x': f"{x:.1f}", 'y': f"{y:.1f}", 'v': fmt(v), 'label': lab})
    ligne = ' '.join(f"{p['x']},{p['y']}" for p in pts)
    bas = f"{mh + h:.1f}"
    aire = f"{pts[0]['x']},{bas} {ligne} {pts[-1]['x']},{bas}"
    grille = [{'y': f"{mh + h - h * k / 4:.1f}", 'v': fmt(vmax * k / 4)}
              for k in range(5)]
    return {'pts': pts, 'ligne': ligne, 'aire': aire, 'grille': grille,
            'pas': 1 if n <= 14 else -(-n // 10)}


def derniers_jours(par_jour, jour_max, nb):
    """Valeurs des nb derniers jours qui se terminent au dernier jour de données."""
    fin = date.fromisoformat(jour_max) if jour_max else date.today()
    jours = [fin - timedelta(days=i) for i in range(nb - 1, -1, -1)]
    return [(j.strftime('%d/%m'), par_jour.get(j.isoformat(), 0)) for j in jours]


def colis_dict(r):
    lib, classe, etape = LIBELLES.get(r.statut, (str(r.statut), 'gris', 0))
    return {'numero': r.numero_suivi, 'agence': r.dernier_agence,
            'agence_nom': d.nom_agence(r.dernier_agence),
            'statut': lib, 'classe': classe, 'etape': etape,
            'date': heure(r.dernier_event_at)}


# ---------------------------------------------------------------
# TABLEAU DE BORD
# ---------------------------------------------------------------
def tableau_bord(request):
    st = d.get_stats()
    total = st['total']
    jours = derniers_jours(st['livres_par_jour'], st['jour_max'], 14)
    delai = st['delai_moyen']
    return render(request, 'core/tableau_bord.html', {
        'page': 'tableau',
        'nb_colis': fmt(total),
        'nb_agences': len(d.agences()),
        'taux': f"{pct(st['livres'], total):.1f}".replace('.', ','),
        'delai': f"{delai:.0f} h" if delai is not None else '—',
        'souffrance': fmt(st['souffrance']),
        'non_livres': fmt(st['non_livres']),
        'courbe': courbe(jours),
        'calcule_le': st['calcule_le'],
    })


def actualiser(request):
    d.get_stats(forcer=True)
    return redirect('tableau_bord')


# ---------------------------------------------------------------
# COLIS
# ---------------------------------------------------------------
def liste_colis(request):
    s = d.cassandra()
    q = request.GET.get('q', '').strip().upper()
    filtre = request.GET.get('filtre', 'tous')
    apres = request.GET.get('apres', '')
    lignes, suivant, message = [], None, ''

    if q:                                            # recherche d'un numéro
        r = s.execute("SELECT * FROM colis_statut WHERE numero_suivi = %s",
                      [q]).one()
        lignes = [r] if r else []
        if not r:
            message = f"Aucun colis ne porte le numéro {q}."
    elif filtre == 'souffrance':                     # table dédiée (Q4)
        seuil = datetime.utcnow() - timedelta(hours=72)
        rows = s.execute(
            "SELECT numero_suivi, statut, dernier_event_at, dernier_agence "
            "FROM colis_non_livres WHERE groupe = 0 AND dernier_event_at < %s "
            "LIMIT 100", [seuil], timeout=60)
        lignes = list(rows)
        message = "Les 100 colis sans scan depuis le plus longtemps."
    else:                                            # parcours page par page
        if apres:
            req = SimpleStatement("SELECT * FROM colis_statut "
                                  "WHERE token(numero_suivi) > token(%s)",
                                  fetch_size=500)
            rows = s.execute(req, [apres], timeout=120)
        else:
            rows = s.execute(SimpleStatement("SELECT * FROM colis_statut",
                                             fetch_size=500), timeout=120)
        lus, dernier, arret = 0, None, False
        for r in rows:
            lus += 1
            dernier = r.numero_suivi
            if filtre in LIBELLES and r.statut != filtre:
                if lus >= 20000:                     # on limite la recherche
                    arret = True
                    break
                continue
            lignes.append(r)
            if len(lignes) >= PAR_PAGE:
                arret = True
                break
        suivant = dernier if arret else None

    return render(request, 'core/colis.html', {
        'page': 'colis', 'colis': [colis_dict(r) for r in lignes],
        'q': q, 'filtre': filtre, 'filtres': FILTRES,
        'suivant': suivant, 'message': message,
    })


def colis_detail(request, numero):
    s = d.cassandra()
    r = s.execute("SELECT * FROM colis_statut WHERE numero_suivi = %s",
                  [numero]).one()
    if r is None:
        raise Http404("Colis introuvable")
    c = colis_dict(r)
    rows = list(s.execute("SELECT * FROM evenements_par_colis "
                          "WHERE numero_suivi = %s", [numero]))
    # rows est dans l'ordre de RÉCEPTION ; le lamport donne l'ordre RÉEL
    evts, max_vu = [], 0
    for e in rows:
        evts.append({
            'lamport': e.lamport, 'type': e.type_evenement,
            'agence': e.agence_code, 'agence_nom': d.nom_agence(e.agence_code),
            'heure': heure(e.horodatage_terminal), 'terminal': e.terminal_id,
            'retard': e.lamport < max_vu,
            'classe': LIBELLES.get(e.type_evenement, ('', 'gris', 0))[1],
            'texte': LIBELLES.get(e.type_evenement, (e.type_evenement,))[0],
        })
        max_vu = max(max_vu, e.lamport)
    evts.sort(key=lambda e: e['lamport'], reverse=True)
    presents = {e['type'] for e in evts}
    etapes = [{'nom': nom, 'fait': code in presents} for code, nom in ETAPES]
    c.update({
        'depart': evts[-1]['agence_nom'] if evts else '—',
        'depart_code': evts[-1]['agence'] if evts else '',
        'nb_evts': len(evts),
        'nb_retards': sum(1 for e in evts if e['retard']),
    })
    return render(request, 'core/colis_detail.html', {
        'page': 'colis', 'c': c, 'evts': evts, 'etapes': etapes})


# ---------------------------------------------------------------
# AGENCES
# ---------------------------------------------------------------
def agences(request):
    st = d.get_stats()
    region = request.GET.get('region', '')
    q = request.GET.get('q', '').strip().lower()
    toutes = d.agences()
    lignes = []
    for a in toutes:
        if region and a['region'] != region:
            continue
        if q and q not in a['code'].lower() and q not in a['nom'].lower():
            continue
        cp = st['par_agence'].get(a['code'], {'livres': 0, 'non_livres': 0})
        lignes.append({**a, 'livres': fmt(cp['livres']),
                       'non_livres': fmt(cp['non_livres'])})
    return render(request, 'core/agences.html', {
        'page': 'agences', 'agences': lignes, 'q': request.GET.get('q', ''),
        'region': region, 'erreur_neo4j': not toutes,
        'regions': sorted({a['region'] for a in toutes}),
        'nb_total': len(toutes)})


def agence_detail(request, code):
    a = d.agence_par_code().get(code)
    if a is None:
        raise Http404("Agence introuvable")
    st = d.get_stats()
    cp = st['par_agence'].get(code, {'livres': 0, 'non_livres': 0})
    par_jour, par_type = d.activite_agence(code, st['jour_max'], 30)
    total_evts = sum(par_type.values())
    types = []
    for t, nom in ETAPES:
        n = par_type.get(t, 0)
        types.append({'nom': LIBELLES[t][0], 'classe': LIBELLES[t][1],
                      'n': fmt(n), 'pct': f"{pct(n, total_evts):.1f}"})
    vmax = max([p[1] for p in par_jour] or [1]) or 1
    return render(request, 'core/agence_detail.html', {
        'page': 'agences', 'a': a,
        'livres': fmt(cp['livres']), 'non_livres': fmt(cp['non_livres']),
        'taux': f"{pct(cp['livres'], cp['livres'] + cp['non_livres']):.1f}".replace('.', ','),
        'total_evts': fmt(total_evts), 'types': types,
        'courbe': courbe(par_jour), 'voisines': d.voisines(code),
        'non_livres_liste': [
            {'numero': n, 'statut': LIBELLES.get(s, (s,))[0],
             'classe': LIBELLES.get(s, ('', 'gris'))[1], 'date': q}
            for n, s, q in st['non_livres_agence'].get(code, [])],
        'jour_max': date.fromisoformat(st['jour_max']).strftime('%d/%m/%Y')
        if st['jour_max'] else '—',
    })


# ---------------------------------------------------------------
# RÉSEAU et ITINÉRAIRES (Neo4j)
# ---------------------------------------------------------------
def reseau(request):
    noeuds, traits, regions = d.disposition_reseau()
    return render(request, 'core/reseau.html', {
        'page': 'reseau', 'noeuds': noeuds, 'traits': traits,
        'regions': regions, 'nb_agences': len(noeuds),
        'nb_liaisons': len(traits), 'erreur_neo4j': not noeuds})


def itineraires(request):
    ags = d.agences()
    dep = request.GET.get('depart', '')
    arr = request.GET.get('arrivee', '')
    resultat, message = None, ''
    if dep and arr:
        if dep == arr:
            message = "Choisissez deux agences différentes."
        else:
            r = d.plus_court_chemin(dep, arr)
            if r is None:
                message = "Aucun chemin trouvé entre ces deux agences."
            else:
                par = d.agence_par_code()
                etapes = [{'code': c, 'nom': par.get(c, {}).get('nom', c),
                           'region': par.get(c, {}).get('region', '')}
                          for c in r['chemin']]
                resultat = {'etapes': etapes, 'nb': len(etapes) - 1,
                            'trajet': ' → '.join(e['code'] for e in etapes),
                            'km': f"{r['km']:.0f}".replace('.', ','),
                            'duree': duree_texte(r['duree'])}
    return render(request, 'core/itineraires.html', {
        'page': 'itineraires', 'agences': ags, 'dep': dep, 'arr': arr,
        'resultat': resultat, 'message': message, 'erreur_neo4j': not ags})


# ---------------------------------------------------------------
# STATISTIQUES
# ---------------------------------------------------------------
COULEURS = {'DEPOT': '#f59e0b', 'TRANSIT': '#2563eb',
            'ARRIVEE': '#7c3aed', 'LIVRAISON': '#16a34a'}


def statistiques(request):
    st = d.get_stats()
    total = st['total']
    # répartition par statut + dégradé du camembert
    statuts, debut, morceaux = [], 0.0, []
    for code, _ in ETAPES:
        n = st['par_statut'].get(code, 0)
        p = pct(n, total)
        statuts.append({'nom': LIBELLES[code][0], 'n': fmt(n),
                        'pct': f"{p:.1f}".replace('.', ','),
                        'couleur': COULEURS[code]})
        morceaux.append(f"{COULEURS[code]} {debut:.2f}% {debut + p:.2f}%")
        debut += p
    # agences et régions
    par = d.agence_par_code()
    agences_tot = []
    regions = {}
    for code, cp in st['par_agence'].items():
        a = par.get(code, {'nom': code, 'region': '—'})
        agences_tot.append((a['nom'], code, cp['livres'], cp['livres'] + cp['non_livres']))
        regions[a['region']] = regions.get(a['region'], 0) + cp['livres'] + cp['non_livres']
    top5 = sorted(agences_tot, key=lambda t: t[2], reverse=True)[:5]
    vmax = top5[0][2] if top5 else 1
    top5 = [{'nom': n, 'code': c, 'n': fmt(l), 'pct': f"{pct(l, vmax):.1f}"}
            for n, c, l, _ in top5]
    rmax = max(regions.values()) if regions else 1
    regions = [{'nom': r, 'n': fmt(n), 'pct': f"{pct(n, rmax):.1f}"}
               for r, n in sorted(regions.items(), key=lambda t: -t[1])]
    # colis livrés par jour (barres)
    jours = derniers_jours(st['livres_par_jour'], st['jour_max'], 14)
    jmax = max([v for _, v in jours] or [1]) or 1
    barres = [{'label': l, 'v': fmt(v), 'h': f"{pct(v, jmax):.1f}"} for l, v in jours]
    # délai
    tr_total = sum(st['delai_tranches']) or 1
    tranches = [{'nom': nom, 'n': n, 'pct': f"{pct(n, max(st['delai_tranches']) or 1):.1f}"}
                for (nom, _, _), n in zip(d.TRANCHES, st['delai_tranches'])]
    delai = st['delai_moyen']
    return render(request, 'core/statistiques.html', {
        'page': 'statistiques',
        'statuts': statuts, 'camembert': ', '.join(morceaux),
        'taux': f"{pct(st['livres'], total):.1f}".replace('.', ','),
        'taux_deg': f"{pct(st['livres'], total):.2f}",
        'livres': fmt(st['livres']), 'non_livres': fmt(st['non_livres']),
        'souffrance': fmt(st['souffrance']), 'total': fmt(total),
        'top5': top5, 'regions': regions, 'barres': barres,
        'delai': f"{delai:.0f}" if delai is not None else '—',
        'delai_n': st['delai_n'], 'tranches': tranches,
        'calcule_le': st['calcule_le'],
    })


# ---------------------------------------------------------------
# SUIVI PUBLIC (page pour le client)
# ---------------------------------------------------------------
def suivi_public(request):
    numero = request.GET.get('numero', '').strip().upper()
    trouve, erreur = None, ''
    if numero:
        s = d.cassandra()
        r = s.execute("SELECT * FROM colis_statut WHERE numero_suivi = %s",
                      [numero]).one()
        if r is None:
            erreur = f"Aucun colis ne porte le numéro {numero}."
        else:
            trouve = colis_dict(r)
            trouve['etapes'] = [{'nom': nom, 'fait': i + 1 <= trouve['etape']}
                                for i, (_, nom) in enumerate(ETAPES)]
    return render(request, 'core/suivi_public.html', {
        'numero': numero, 'trouve': trouve, 'erreur': erreur})

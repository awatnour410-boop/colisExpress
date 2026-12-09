"""Pour aller plus loin (obligatoire pour un trinôme) : réacheminement automatique
quand une liaison du réseau est coupée.

Principe :
1. une liaison coupée change de type dans Neo4j : LIAISON -> LIAISON_COUPEE
   (apoc.refactor.setType garde ses propriétés). Dijkstra (apoc.algo.dijkstra sur le type
   'LIAISON') l'ignore donc automatiquement, sans modifier aucune autre requête ;
2. on cherche les colis non livrés (table colis_non_livres, une partition par agence) dont
   l'itinéraire restant (agence du dernier scan -> agence de destination) empruntait la liaison ;
3. on recalcule leur itinéraire sans la liaison et on journalise chaque décision dans la table
   Cassandra `reacheminements` (une partition par coupure).
Le rétablissement remet le type LIAISON : les itinéraires d'origine redeviennent les plus courts.
Les durées et distances du réseau sont SIMULÉES.
"""
from datetime import datetime, timezone

from src import bases, requetes

COUPEE = "LIAISON_COUPEE"


def cle_liaison(a, b):
    """Identifiant d'une liaison, indépendant du sens : 'AG-015|AG-035'."""
    return "|".join(sorted([a, b]))


def _changer_type(a, b, ancien, nouveau):
    lignes = bases.cypher(
        f"MATCH (x:Agence {{code: $a}})-[l:{ancien}]-(y:Agence {{code: $b}}) "
        f"CALL apoc.refactor.setType(l, '{nouveau}') YIELD output RETURN count(output) AS n", a=a, b=b)
    return lignes[0]["n"] if lignes else 0


def couper(a, b):
    """Coupe la liaison a–b (les deux sens). Renvoie le nombre de relations modifiées."""
    return _changer_type(a, b, "LIAISON", COUPEE)


def retablir(a, b):
    """Rétablit la liaison a–b."""
    return _changer_type(a, b, COUPEE, "LIAISON")


def coupees():
    """Liaisons actuellement coupées."""
    return bases.cypher(f"MATCH (x:Agence)-[l:{COUPEE}]->(y:Agence) "
                        "RETURN x.code AS de, y.code AS vers, l.duree_h AS duree_h ORDER BY de, vers")


def _emprunte(chemin, a, b):
    """Vrai si le chemin (liste de codes) passe par la liaison a–b, dans un sens ou dans l'autre."""
    paires = {frozenset(p) for p in zip(chemin, chemin[1:])}
    return frozenset((a, b)) in paires


def colis_en_route(keyspace=None):
    """Colis non livrés avec leur agence courante et leur destination (lectures en cohérence ONE)."""
    s = requetes._s(keyspace)
    codes = [x["code"] for x in requetes.agences(actives=False)]
    prep = requetes._prep_lecture(s, "SELECT numero_suivi, agence_code FROM colis_non_livres WHERE agence_code = ?")
    courants = {}
    for ok, rows in requetes._en_parallele(s, prep, [(c,) for c in codes]):
        if ok:
            for r in rows:
                courants[r.numero_suivi] = r.agence_code
    numeros = sorted(courants)
    prep2 = requetes._prep_lecture(s, "SELECT numero_suivi, agence_destination FROM colis_statut WHERE numero_suivi = ?")
    colis = []
    for ok, rows in requetes._en_parallele(s, prep2, [(n,) for n in numeros], concurrence=32):
        r = rows.one() if ok else None
        if r and r.agence_destination and r.agence_destination != courants[r.numero_suivi]:
            colis.append({"numero": r.numero_suivi, "courante": courants[r.numero_suivi],
                          "destination": r.agence_destination})
    return colis


def reacheminer(a, b, keyspace=None, garder_coupee=True, journaliser=True):
    """Coupe la liaison a–b, réachemine les colis concernés et renvoie le bilan.

    garder_coupee=False : simulation (la liaison est rétablie à la fin).
    """
    colis = colis_en_route(keyspace)
    paires = sorted({(c["courante"], c["destination"]) for c in colis})
    # 1. itinéraires AVANT la coupure (un calcul par couple courante -> destination)
    avant = {p: requetes.itineraire(*p) for p in paires}
    touchees = [p for p in paires if avant[p] and _emprunte(avant[p]["chemin"], a, b)]
    n = couper(a, b)
    if n == 0:
        raise ValueError(f"liaison {a}–{b} introuvable ou déjà coupée")
    instant = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)  # UTC, comme Cassandra
    try:
        # 2. itinéraires APRÈS la coupure, seulement pour les couples touchés
        apres = {p: requetes.itineraire(*p) for p in touchees}
        concernes = [c for c in colis if (c["courante"], c["destination"]) in apres]
        if journaliser and concernes:
            s = requetes._s(keyspace)
            prep = s.prepare("INSERT INTO reacheminements (liaison, coupee_le, numero_suivi, agence_courante, "
                             "destination, ancien_chemin, nouveau_chemin, ancienne_duree_h, nouvelle_duree_h) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)")
            params = []
            for c in concernes:
                p = (c["courante"], c["destination"])
                nv = apres[p]
                params.append((cle_liaison(a, b), instant, c["numero"], p[0], p[1], avant[p]["chemin"],
                               nv["chemin"] if nv else [], avant[p]["duree"], nv["duree"] if nv else None))
            requetes._en_parallele(s, prep, params, concurrence=32)
        couples = []
        for p in touchees:
            nv = apres[p]
            couples.append({"courante": p[0], "destination": p[1],
                            "colis": sum(1 for c in concernes if (c["courante"], c["destination"]) == p),
                            "ancien": " → ".join(avant[p]["chemin"]), "ancienne_duree_h": avant[p]["duree"],
                            "nouveau": " → ".join(nv["chemin"]) if nv else "AUCUN CHEMIN",
                            "nouvelle_duree_h": nv["duree"] if nv else None,
                            "surcout_h": round(nv["duree"] - avant[p]["duree"], 2) if nv else None})
        couples.sort(key=lambda x: -x["colis"])
        sans_chemin = sum(x["colis"] for x in couples if x["nouvelle_duree_h"] is None)
        ponderes = [(x["colis"], x["surcout_h"]) for x in couples if x["surcout_h"] is not None]
        total = sum(k for k, _ in ponderes)
        return {"liaison": cle_liaison(a, b), "coupee_le": instant, "colis_en_route": len(colis),
                "couples_examines": len(paires), "couples_touches": len(touchees),
                "colis_reachemines": len(concernes) - sans_chemin, "colis_sans_chemin": sans_chemin,
                "surcout_moyen_h": round(sum(k * v for k, v in ponderes) / total, 2) if total else 0.0,
                "couples": couples, "liaison_maintenue_coupee": garder_coupee}
    finally:
        if not garder_coupee:
            retablir(a, b)

"""Interface en ligne de commande de ColisExpress (exigence E9).

Dans le conteneur de l'application :
    docker compose exec app python -m src.cli <commande> [arguments]

Requêtes métier (identiques au README et au rapport) :
    q1 NUMERO                 historique d'un colis (ordre de réception et ordre de Lamport)
    q2 AGENCE JOUR            colis arrivés dans une agence un jour donné
    q3 DEPART ARRIVEE         itinéraire le plus court pondéré (Dijkstra dans Neo4j)
    q4 [--seuil 72]           colis en souffrance (aucun scan depuis plus de 72 h)
    q5 JOUR                   agences de transit (hubs) saturées un jour donné
    q6 NUMERO                 suivi public : état courant d'un colis
    q7 AGENCE JOUR            colis déposés dans une agence un jour donné
    q8 AGENCE                 agences voisines (liaisons directes)
    q9 AGENCE JOUR [--jours]  activité d'une agence sur plusieurs jours
Traitements analytiques :
    a1 [--max-colis N]        délai moyen et médian par liaison (map-reduce)
    a2                        taux de livraison en moins de 48 h (tous les colis)
    a3                        agences les plus centrales (Cypher + APOC)
    a4 DEBUT FIN              jours de saturation des hubs sur une période
    ordre [--max-colis N]     comparaison des ordres : terminal, timeuuid, Lamport
Pour aller plus loin (trinôme) — réacheminement quand une liaison est coupée :
    couper A B [--simulation] coupe la liaison A–B et réachemine les colis concernés
                              (--simulation : la liaison est rétablie à la fin)
    retablir A B              rétablit la liaison A–B
    coupees                   liaisons actuellement coupées
Options communes : --keyspace, --json (sortie brute), --sortie FICHIER (enregistre le JSON).
"""
import argparse
import json
import sys
import time
from datetime import date, datetime

from src import ordre, reacheminement, requetes


def _txt(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float):
        return f"{v:g}"
    return "—" if v is None else str(v)


def tableau(lignes, colonnes=None, maxi=None):
    """Affiche une liste de dictionnaires sous forme de tableau aligné."""
    if not lignes:
        print("  (aucune ligne)")
        return
    colonnes = colonnes or list(lignes[0].keys())
    vues = lignes[:maxi] if maxi else lignes
    largeurs = {c: max(len(c), *(len(_txt(l.get(c))) for l in vues)) for c in colonnes}
    print("  " + "  ".join(c.ljust(largeurs[c]) for c in colonnes))
    print("  " + "  ".join("-" * largeurs[c] for c in colonnes))
    for l in vues:
        print("  " + "  ".join(_txt(l.get(c)).ljust(largeurs[c]) for c in colonnes))
    if maxi and len(lignes) > maxi:
        print(f"  … {len(lignes) - maxi} ligne(s) de plus")


def executer(a):
    ks = a.keyspace
    c = a.commande
    if c == "q1":
        r = requetes.historique(a.numero, ks)
        print(f"Q1 — historique de {a.numero} : {len(r['reception'])} événement(s)")
        print("Ordre de RÉCEPTION (regroupement de la table, timeuuid) :")
        tableau(r["reception"], ["recu", "type", "agence", "terminal", "heure_terminal", "lamport"])
        print("Ordre de LAMPORT (ordre causal reconstitué) :")
        tableau(r["lamport"], ["lamport", "type", "agence", "terminal", "heure_terminal", "recu"])
    elif c in ("q2", "q7"):
        typ = "ARRIVEE" if c == "q2" else "DEPOT"
        r = requetes.colis_du_jour(a.agence, a.jour, typ, ks)
        print(f"{c.upper()} — colis {'arrivés à' if c == 'q2' else 'déposés à'} {a.agence} le {a.jour} : {len(r)}")
        tableau(r, maxi=a.max)
    elif c == "q3":
        r = requetes.itineraire(a.depart, a.arrivee)
        if r is None:
            print("Q3 — aucun chemin")
        else:
            print(f"Q3 — {a.depart} → {a.arrivee} : {' → '.join(r['chemin'])}")
            print(f"  durée {r['duree']:g} h, {r['km']:g} km, {len(r['chemin']) - 1} liaison(s) (durées SIMULÉES)")
    elif c == "q4":
        r = requetes.colis_en_souffrance(a.seuil, keyspace=ks)
        print(f"Q4 — colis sans scan depuis plus de {a.seuil} h à la date de référence "
              f"{_txt(r['reference'])} : {r['total']}")
        tableau(r["colis"], ["numero", "statut", "agence", "dernier_scan", "heures_sans_scan"], maxi=a.max)
    elif c == "q5":
        r = requetes.agences_saturees(a.jour, a.facteur, ks)
        print(f"Q5 — hubs le {r['jour']} : moyenne {r['moyenne']} scans de transit, "
              f"saturé si > {r['facteur']} × la moyenne")
        tableau(r["hubs"], ["code", "region", "transit", "ratio", "stock_non_livres", "saturee"])
    elif c == "q6":
        r = requetes.statut(a.numero, ks)
        print(f"Q6 — suivi public de {a.numero}")
        tableau([r] if r else [])
    elif c == "q8":
        r = requetes.voisines(a.agence)
        print(f"Q8 — voisines de {a.agence} : {len(r)}")
        tableau(r)
    elif c == "q9":
        r = requetes.activite(a.agence, a.jour, a.jours, ks)
        print(f"Q9 — activité de {a.agence} sur {a.jours} jour(s) jusqu'au {a.jour}")
        tableau(r)
    elif c == "a1":
        r = requetes.delai_par_liaison(a.max_colis, ks)
        print(f"A1 — délai par liaison sur {r['colis_examines']} colis (heures ; réseau = durée SIMULÉE)")
        tableau(r["liaisons"], maxi=a.max)
    elif c == "a2":
        r = requetes.livraison_48h(ks)
        print("A2 — livraison en moins de 48 h")
        tableau([{k: v for k, v in r.items() if k != "par_statut"}])
        print("Répartition par statut :")
        tableau([r["par_statut"]])
    elif c == "a3":
        r = requetes.centralite()
        print("A3 — agences les plus centrales (intermédiarité pondérée, degré, proximité)")
        tableau(r, ["code", "region", "hub", "intermediarite", "degre", "proximite_h"], maxi=a.max)
    elif c == "a4":
        r = requetes.saturation_periode(a.debut, a.fin, keyspace=ks)
        print(f"A4 — saturation des hubs du {r['debut']} au {r['fin']} ({r['jours']} jours)")
        tableau(r["hubs"])
    elif c == "ordre":
        r = ordre.comparer(a.max_colis, ks)
        print(f"Ordres comparés sur {r['colis']} colis, {r['evenements']} événements")
        tableau([{"methode": m, "colis_mal_ordonnes": r["colis_mal_ordonnes"][m],
                  "taux_colis_pct": r["taux_colis_mal_ordonnes_pct"][m],
                  "paires_inversees": r["paires_inversees"][m],
                  "taux_paires_pct": r["taux_paires_inversees_pct"][m]} for m in ordre.METHODES])
        for e in r["exemples"]:
            print(f"  ex. {e['numero']} : réel {e['reel']} | terminal {e['terminal']} | "
                  f"timeuuid {e['timeuuid']} | Lamport {e['lamport']}")
    elif c == "couper":
        r = reacheminement.reacheminer(a.a, a.b, ks, garder_coupee=not a.simulation)
        print(f"Coupure de la liaison {a.a}–{a.b} ({'simulation, liaison rétablie' if a.simulation else 'liaison maintenue coupée'})")
        print(f"  colis en route : {r['colis_en_route']} ; couples (agence courante, destination) examinés : "
              f"{r['couples_examines']}, touchés : {r['couples_touches']}")
        print(f"  colis réacheminés : {r['colis_reachemines']} ; sans autre chemin : {r['colis_sans_chemin']} ; "
              f"surcoût moyen : {r['surcout_moyen_h']:g} h (durées SIMULÉES)")
        tableau(r["couples"], ["courante", "destination", "colis", "ancien", "nouveau", "surcout_h"], maxi=a.max)
    elif c == "retablir":
        n = reacheminement.retablir(a.a, a.b)
        r = {"liaison": reacheminement.cle_liaison(a.a, a.b), "relations_retablies": n}
        print(f"Liaison {a.a}–{a.b} : {'rétablie' if n else 'n était pas coupée'}")
    elif c == "coupees":
        r = reacheminement.coupees()
        print(f"Liaisons coupées : {len(r)}")
        tableau(r)
    else:
        raise SystemExit(f"commande inconnue : {c}")
    return r


def analyseur():
    p = argparse.ArgumentParser(prog="python -m src.cli", description="ColisExpress — requêtes et analyses",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("--keyspace", default=None)
    p.add_argument("--json", action="store_true", help="afficher le résultat brut en JSON")
    p.add_argument("--sortie", help="enregistrer le résultat JSON dans ce fichier")
    p.add_argument("--max", type=int, default=20, help="lignes affichées au plus (défaut 20)")
    sp = p.add_subparsers(dest="commande", required=True)
    for nom in ("q1", "q6"):
        sp.add_parser(nom).add_argument("numero")
    for nom in ("q2", "q7"):
        x = sp.add_parser(nom)
        x.add_argument("agence")
        x.add_argument("jour")
    x = sp.add_parser("q3")
    x.add_argument("depart")
    x.add_argument("arrivee")
    sp.add_parser("q4").add_argument("--seuil", type=float, default=72)
    x = sp.add_parser("q5")
    x.add_argument("jour")
    x.add_argument("--facteur", type=float, default=requetes.FACTEUR_SATURATION)
    sp.add_parser("q8").add_argument("agence")
    x = sp.add_parser("q9")
    x.add_argument("agence")
    x.add_argument("jour")
    x.add_argument("--jours", type=int, default=7)
    sp.add_parser("a1").add_argument("--max-colis", type=int, default=None)
    sp.add_parser("a2")
    sp.add_parser("a3")
    x = sp.add_parser("a4")
    x.add_argument("debut")
    x.add_argument("fin")
    sp.add_parser("ordre").add_argument("--max-colis", type=int, default=None)
    for nom in ("couper", "retablir"):
        x = sp.add_parser(nom)
        x.add_argument("a")
        x.add_argument("b")
        if nom == "couper":
            x.add_argument("--simulation", action="store_true")
    sp.add_parser("coupees")
    return p


def main(argv=None):
    a = analyseur().parse_args(argv)
    t0 = time.time()
    r = executer(a)
    print(f"[{a.commande} exécutée en {time.time() - t0:.3f} s]")
    if a.json:
        print(json.dumps(r, default=_txt, ensure_ascii=False, indent=1))
    if a.sortie:
        with open(a.sortie, "w", encoding="utf-8") as f:
            json.dump(r, f, default=_txt, ensure_ascii=False, indent=1)
        print(f"Résultat enregistré dans {a.sortie}")


if __name__ == "__main__":
    sys.exit(main())

"""Écritures de l'application : création d'un colis, scan (changement de statut), suppression.

Concurrence (exigence E5) : deux postes peuvent scanner le même colis au même moment.
Chaque scan lit l'étiquette de Lamport du colis (colis_statut.lamport) et écrit étiquette + 1.
- Version naïve (lwt=False) : lecture puis écriture. Deux scans simultanés lisent la même
  étiquette et écrivent la même valeur : mise à jour perdue et doublon de Lamport.
- Version corrigée (lwt=True) : UPDATE … IF lamport = <valeur lue> (LWT, consensus Paxos).
  Un seul des deux scans réussit ; l'autre relit l'étiquette et recommence.
"""
import random
import time
from datetime import datetime, timezone

from cassandra import ConsistencyLevel
from cassandra.query import BatchStatement, BatchType, SimpleStatement
from cassandra.util import datetime_from_uuid1, uuid_from_time

from src import bases

STATUTS = ["DEPOT", "TRANSIT", "TRI", "ARRIVEE", "LIVRAISON"]


class NumeroExiste(Exception):
    """Ce numéro de suivi est déjà utilisé."""


class ConflitPersistant(Exception):
    """La LWT a échoué trop de fois d'affilée (forte contention)."""


_prep = {}


def _p(cql, keyspace=None):
    s = bases.cassandra(keyspace)
    cle = (keyspace, cql)
    if cle not in _prep:
        _prep[cle] = s.prepare(cql)
    return _prep[cle]


def maintenant():
    """Heure UTC sans fuseau (format des timestamps lus dans Cassandra)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _nouvel_event_id(t):
    return uuid_from_time(t, node=random.getrandbits(48), clock_seq=random.getrandbits(14))


def creer_colis(agence, numero=None, keyspace=None):
    """Dépôt d'un colis. La LWT IF NOT EXISTS réserve le numéro, même en cas d'ajouts simultanés."""
    s = bases.cassandra(keyspace)
    t = maintenant()
    essais = [numero] if numero else [f"CX-{random.randint(5_000_000, 9_999_999)}" for _ in range(10)]
    retenu = None
    for n in essais:
        r = s.execute("INSERT INTO colis_statut (numero_suivi, statut, dernier_event_at, dernier_agence, livre, "
                      "agence_depot, depose_le, lamport) VALUES (%s, 'DEPOT', %s, %s, false, %s, %s, 1) "
                      "IF NOT EXISTS", [n, t, agence, agence, t], execution_profile=bases.PROFIL_STATUT)
        if r.was_applied:
            retenu = n
            break
    if retenu is None:
        raise NumeroExiste(numero or "numéro")
    eid = _nouvel_event_id(t)
    lot = BatchStatement(batch_type=BatchType.LOGGED)       # 3 tables : tout ou rien
    lot.add(_p("INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, agence_code, "
               "terminal_id, horodatage_terminal, lamport) VALUES (?,?,?,?,?,?,?)", keyspace),
            (retenu, eid, "DEPOT", agence, f"WEB-{agence}", t, 1))
    lot.add(_p("INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, event_id, "
               "numero_suivi) VALUES (?,?,?,?,?)", keyspace), (agence, t.date(), "DEPOT", eid, retenu))
    lot.add(_p("INSERT INTO colis_non_livres (agence_code, dernier_event_at, numero_suivi, statut) "
               "VALUES (?,?,?,?)", keyspace), (agence, t, retenu, "DEPOT"))
    try:
        s.execute(lot, execution_profile=bases.PROFIL_STATUT)
    except Exception:
        s.execute("DELETE FROM colis_statut WHERE numero_suivi = %s IF EXISTS", [retenu],
                  execution_profile=bases.PROFIL_STATUT)
        raise
    return retenu


def _verifier_cas(s, numero, valeur, t):
    """Après une LWT au résultat inconnu : notre mise à jour est-elle celle qui a été retenue ?"""
    for _ in range(5):
        try:
            r = s.execute(SimpleStatement("SELECT lamport, dernier_event_at FROM colis_statut "
                                          "WHERE numero_suivi = %s", consistency_level=ConsistencyLevel.SERIAL),
                          [numero], timeout=20).one()
            return bool(r and r.lamport == valeur and r.dernier_event_at == t.replace(microsecond=t.microsecond // 1000 * 1000))
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    return False


def enregistrer_scan(numero, nouveau, agence=None, lwt=True, pause=0.0, keyspace=None, max_essais=50):
    """Ajoute un scan au colis et met à jour son état. Renvoie la valeur de Lamport écrite,
    ou None si le colis n'existe pas. `pause` élargit volontairement la fenêtre entre la lecture
    et l'écriture (démonstration de la course, tests uniquement)."""
    s = bases.cassandra(keyspace)
    for _ in range(max_essais):
        st = s.execute("SELECT statut, dernier_event_at, dernier_agence, livre, lamport FROM colis_statut "
                       "WHERE numero_suivi = %s", [numero], execution_profile=bases.PROFIL_STATUT).one()
        if st is None:
            return None
        etiquette = st.lamport or 0
        valeur = etiquette + 1          # poste web : horloge locale à 0, donc max(0, étiquette) + 1
        ag = agence or st.dernier_agence
        t = maintenant()
        livre = nouveau == "LIVRAISON"
        if pause:
            time.sleep(pause)
        if lwt:
            try:
                r = s.execute("UPDATE colis_statut SET statut = %s, dernier_event_at = %s, dernier_agence = %s, "
                              "livre = %s, lamport = %s WHERE numero_suivi = %s IF lamport = %s",
                              [nouveau, t, ag, livre, valeur, numero, st.lamport],
                              execution_profile=bases.PROFIL_STATUT)
                applique = r.was_applied
            except Exception:  # noqa: BLE001
                # délai Paxos dépassé (« CAS result unknown ») : l'écriture a pu passer ou non.
                # Une lecture SERIAL termine le tour Paxos en cours et donne la valeur engagée.
                applique = _verifier_cas(s, numero, valeur, t)
            if not applique:
                time.sleep(random.uniform(0.02, 0.2))       # un autre scan est passé avant : on relit
                continue
        else:
            s.execute("UPDATE colis_statut SET statut = %s, dernier_event_at = %s, dernier_agence = %s, "
                      "livre = %s, lamport = %s WHERE numero_suivi = %s",
                      [nouveau, t, ag, livre, valeur, numero], execution_profile=bases.PROFIL_STATUT)
        eid = _nouvel_event_id(t)
        lot = BatchStatement(batch_type=BatchType.LOGGED)
        lot.add(_p("INSERT INTO evenements_par_colis (numero_suivi, event_id, type_evenement, agence_code, "
                   "terminal_id, horodatage_terminal, lamport) VALUES (?,?,?,?,?,?,?)", keyspace),
                (numero, eid, nouveau, ag, f"WEB-{ag}", t, valeur))
        lot.add(_p("INSERT INTO evenements_par_agence_jour (agence_code, jour, type_evenement, event_id, "
                   "numero_suivi) VALUES (?,?,?,?,?)", keyspace), (ag, t.date(), nouveau, eid, numero))
        if not st.livre and st.dernier_event_at is not None:
            lot.add(_p("DELETE FROM colis_non_livres WHERE agence_code = ? AND dernier_event_at = ? "
                       "AND numero_suivi = ?", keyspace), (st.dernier_agence, st.dernier_event_at, numero))
        if not livre:
            lot.add(_p("INSERT INTO colis_non_livres (agence_code, dernier_event_at, numero_suivi, statut) "
                       "VALUES (?,?,?,?)", keyspace), (ag, t, numero, nouveau))
        s.execute(lot, execution_profile=bases.PROFIL_STATUT)
        return valeur
    raise ConflitPersistant(numero)


def supprimer_colis(numero, keyspace=None):
    """Efface le colis de toutes les tables (lot journalisé). False s'il n'existe pas."""
    s = bases.cassandra(keyspace)
    st = s.execute("SELECT livre, dernier_agence, dernier_event_at, statut FROM colis_statut "
                   "WHERE numero_suivi = %s", [numero], execution_profile=bases.PROFIL_STATUT).one()
    if st is None:
        return None
    evts = list(s.execute("SELECT event_id, type_evenement, agence_code FROM evenements_par_colis "
                          "WHERE numero_suivi = %s", [numero], execution_profile=bases.PROFIL_STATUT))
    lot = BatchStatement(batch_type=BatchType.LOGGED)
    del_ag = _p("DELETE FROM evenements_par_agence_jour WHERE agence_code = ? AND jour = ? "
                "AND type_evenement = ? AND event_id = ?", keyspace)
    for e in evts:
        # la partition (agence, jour) utilise le jour de RÉCEPTION, porté par le timeuuid
        lot.add(del_ag, (e.agence_code, datetime_from_uuid1(e.event_id).date(), e.type_evenement, e.event_id))
    if not st.livre and st.dernier_event_at is not None:
        lot.add(_p("DELETE FROM colis_non_livres WHERE agence_code = ? AND dernier_event_at = ? "
                   "AND numero_suivi = ?", keyspace), (st.dernier_agence, st.dernier_event_at, numero))
    lot.add(_p("DELETE FROM evenements_par_colis WHERE numero_suivi = ?", keyspace), (numero,))
    lot.add(_p("DELETE FROM colis_statut WHERE numero_suivi = ?", keyspace), (numero,))
    s.execute(lot, execution_profile=bases.PROFIL_STATUT)
    return st._asdict()

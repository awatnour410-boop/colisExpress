# core/tests.py : vérifie qui peut ouvrir quelle page.
# Lancer :  python manage.py test core
# Cassandra et Neo4j sont remplacés par de faux objets : pas besoin de Docker.

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.hashers import identify_hasher
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from . import donnees as d
from .models import CompteAgence

AGENCES = [
    {'code': 'AG-001', 'nom': 'Agence Centre 1', 'region': 'Centre', 'hub': True, 'rang': 0,
     'taille': 7, 'active': True},
    {'code': 'AG-002', 'nom': 'Agence Centre 2', 'region': 'Centre', 'hub': False, 'rang': 1,
     'taille': 7, 'active': True},
]
STATS = {
    'calcule_le': '01/01/2026 10:00', 'total': 10, 'livres': 5, 'non_livres': 5,
    'souffrance': 1, 'par_statut': {}, 'livres_par_jour': {}, 'jour_max': '2026-11-10',
    'par_agence': {}, 'non_livres_agence': {}, 'delai_moyen': 20.0, 'delai_n': 1,
    'delai_tranches': [0, 0, 0, 0, 0],
}


def faux_colis(numero='CX-0000001', agence='AG-001'):
    return SimpleNamespace(numero_suivi=numero, statut='DEPOT', livre=False,
                           dernier_event_at=datetime(2026, 11, 10, 10, 0),
                           dernier_agence=agence)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        for nom, code, role, mdp in [('Colis Express', '', 'siege', 'mdp-siege'),
                                     ('Agence Centre 1', 'AG-001', 'agence', 'mdp-un'),
                                     ('Agence Centre 2', 'AG-002', 'agence', 'mdp-deux')]:
            c = CompteAgence(nom=nom, code_agence=code, role=role)
            c.definir_mot_de_passe(mdp)
            c.save()
        # faux accès aux bases
        for cible, valeur in [
            ('agences', AGENCES), ('get_stats', STATS),
            ('activite_agence', ([('01/11', 3)], {'DEPOT': 3})),
            ('voisines', []), ('colis_deposes', [faux_colis()]),
        ]:
            p = patch.object(d, cible, return_value=valeur)
            p.start()
            self.addCleanup(p.stop)

    def entrer(self, nom, mdp):
        return self.client.post(reverse('connexion'), {'nom': nom, 'mot_de_passe': mdp})


class AccesTests(Base):
    def test_client_voit_seulement_le_suivi(self):
        self.assertEqual(self.client.get(reverse('suivi_public')).status_code, 200)
        self.assertEqual(self.client.get(reverse('connexion')).status_code, 200)
        for nom in ['tableau_bord', 'colis', 'agences', 'reseau', 'itineraires',
                    'statistiques', 'tableau_agence', 'actualiser']:
            r = self.client.get(reverse(nom))
            self.assertRedirects(r, f"{reverse('connexion')}?next={reverse(nom)}",
                                 fetch_redirect_response=False, msg_prefix=nom)
        r = self.client.get(reverse('colis_detail', args=['CX-0000001']))
        self.assertEqual(r.status_code, 302)

    def test_client_ne_peut_pas_ajouter_ni_supprimer(self):
        r = self.client.post(reverse('colis_ajouter'), {'numero': ''})
        self.assertEqual(r.status_code, 302)
        self.assertIn('/connexion/', r['Location'])
        r = self.client.post(reverse('colis_supprimer', args=['CX-0000001']))
        self.assertIn('/connexion/', r['Location'])

    def test_bouton_se_connecter_sur_la_page_publique(self):
        r = self.client.get(reverse('suivi_public'))
        self.assertContains(r, 'Se connecter')
        self.assertContains(r, reverse('connexion'))

    def test_agence_connexion_ok_puis_son_tableau(self):
        r = self.entrer('agence centre 1', 'mdp-un')          # majuscules sans importance
        self.assertRedirects(r, reverse('tableau_agence'), fetch_redirect_response=False)
        r = self.client.get(reverse('tableau_agence'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Ajouter un colis')
        self.assertContains(r, 'CX-0000001')
        self.assertContains(r, 'Se déconnecter')
        self.assertNotContains(r, 'Statistiques')              # pas le menu de Colis Express

    def test_agence_bloquee_sur_les_pages_du_siege(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        for nom in ['tableau_bord', 'colis', 'agences', 'reseau', 'itineraires',
                    'statistiques', 'actualiser']:
            r = self.client.get(reverse(nom))
            self.assertRedirects(r, reverse('tableau_agence'),
                                 fetch_redirect_response=False, msg_prefix=nom)
        r = self.client.get(reverse('agence_detail', args=['AG-002']))
        self.assertRedirects(r, reverse('tableau_agence'), fetch_redirect_response=False)

    def test_siege_connexion_et_tableau_global(self):
        r = self.entrer('Colis Express', 'mdp-siege')
        self.assertRedirects(r, reverse('tableau_bord'), fetch_redirect_response=False)
        r = self.client.get(reverse('tableau_bord'))
        self.assertContains(r, 'Ajouter un colis')
        self.assertContains(r, 'Agence Centre 2')             # liste des agences dans la fenêtre
        self.assertEqual(self.client.get(reverse('statistiques')).status_code, 200)
        # le siège n'a pas le tableau d'une agence
        r = self.client.get(reverse('tableau_agence'))
        self.assertRedirects(r, reverse('tableau_bord'), fetch_redirect_response=False)

    def test_mauvais_mot_de_passe_et_mauvais_nom(self):
        for nom, mdp in [('Agence Centre 1', 'faux'), ('Agence Inconnue', 'mdp-un')]:
            r = self.entrer(nom, mdp)
            self.assertContains(r, "Nom de l&#x27;agence ou mot de passe incorrect")
        self.assertEqual(self.client.get(reverse('tableau_agence')).status_code, 302)

    def test_un_mot_de_passe_ne_marche_que_pour_son_agence(self):
        r = self.entrer('Agence Centre 1', 'mdp-deux')
        self.assertContains(r, 'incorrect')

    def test_compte_desactive(self):
        CompteAgence.objects.filter(code_agence='AG-001').update(actif=False)
        self.assertContains(self.entrer('Agence Centre 1', 'mdp-un'), 'incorrect')

    def test_blocage_apres_5_erreurs(self):
        for _ in range(5):
            self.entrer('Agence Centre 1', 'faux')
        r = self.entrer('Agence Centre 1', 'mdp-un')           # même le bon mot de passe
        self.assertContains(r, "Trop d")
        self.assertEqual(self.client.get(reverse('tableau_agence')).status_code, 302)

    def test_mot_de_passe_stocke_en_hash(self):
        c = CompteAgence.objects.get(code_agence='AG-001')
        self.assertNotIn('mdp-un', c.mot_de_passe)
        # empreinte reconnue par Django (PBKDF2 en service, MD5 rapide dans les réglages de test)
        self.assertTrue(identify_hasher(c.mot_de_passe).algorithm)

    def test_deconnexion(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        r = self.client.post(reverse('deconnexion'))
        self.assertRedirects(r, reverse('suivi_public'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('tableau_agence')).status_code, 302)
        self.assertEqual(self.client.get(reverse('deconnexion')).status_code, 405)   # POST seulement

    def test_next_vers_un_autre_site_est_refuse(self):
        r = self.client.post(reverse('connexion'), {
            'nom': 'Colis Express', 'mot_de_passe': 'mdp-siege',
            'next': 'https://pirate.example/'})
        self.assertRedirects(r, reverse('tableau_bord'), fetch_redirect_response=False)


class AjouterSupprimerTests(Base):
    def test_agence_ajoute_chez_elle_meme_si_elle_triche(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        with patch.object(d, 'ajouter_colis', return_value='CX-5000001') as ajout:
            r = self.client.post(reverse('colis_ajouter'),
                                 {'agence': 'AG-002', 'numero': '', 'next': reverse('tableau_agence')})
        ajout.assert_called_once_with('AG-001', None)           # AG-002 ignoré
        self.assertRedirects(r, reverse('tableau_agence'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('tableau_agence')), 'CX-5000001 ajouté')

    def test_siege_choisit_l_agence(self):
        self.entrer('Colis Express', 'mdp-siege')
        with patch.object(d, 'ajouter_colis', return_value='CX-5000002') as ajout:
            self.client.post(reverse('colis_ajouter'), {'agence': 'AG-002', 'numero': 'cx-0000042'})
        ajout.assert_called_once_with('AG-002', 'CX-0000042')
        with patch.object(d, 'ajouter_colis') as ajout:
            self.client.post(reverse('colis_ajouter'), {'agence': 'AG-999'})
        ajout.assert_not_called()

    def test_numero_invalide_ou_deja_pris(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        with patch.object(d, 'ajouter_colis') as ajout:
            self.client.post(reverse('colis_ajouter'), {'numero': 'abc'})
        ajout.assert_not_called()
        with patch.object(d, 'ajouter_colis', side_effect=d.NumeroExiste('CX-0000001')):
            r = self.client.post(reverse('colis_ajouter'), {'numero': 'CX-0000001'}, follow=True)
        self.assertContains(r, 'existe déjà')

    def test_agence_supprime_seulement_ses_colis(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        with patch.object(d, 'agence_de_depot', return_value='AG-002'), \
             patch.object(d, 'supprimer_colis') as sup:
            r = self.client.post(reverse('colis_supprimer', args=['CX-0000009']), follow=True)
        sup.assert_not_called()
        self.assertContains(r, 'seulement les colis')
        with patch.object(d, 'agence_de_depot', return_value='AG-001'), \
             patch.object(d, 'supprimer_colis', return_value=True) as sup:
            r = self.client.post(reverse('colis_supprimer', args=['CX-0000001']), follow=True)
        sup.assert_called_once_with('CX-0000001')
        self.assertContains(r, 'Colis CX-0000001 supprimé')

    def test_siege_supprime_n_importe_quel_colis(self):
        self.entrer('Colis Express', 'mdp-siege')
        with patch.object(d, 'agence_de_depot') as origine, \
             patch.object(d, 'supprimer_colis', return_value=True) as sup:
            self.client.post(reverse('colis_supprimer', args=['CX-0000009']))
        origine.assert_not_called()
        sup.assert_called_once_with('CX-0000009')

    def test_suppression_et_ajout_refuses_en_get(self):
        self.entrer('Colis Express', 'mdp-siege')
        self.assertEqual(self.client.get(reverse('colis_ajouter')).status_code, 405)
        self.assertEqual(self.client.get(reverse('colis_supprimer', args=['CX-0000001'])).status_code, 405)

    def test_csrf_obligatoire(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.post(reverse('connexion'), {'nom': 'x', 'mot_de_passe': 'y'})   # refusé (403)
        r = c.post(reverse('connexion'), {'nom': 'Colis Express', 'mot_de_passe': 'mdp-siege'})
        self.assertEqual(r.status_code, 403)

    def test_bouton_supprimer_visible_dans_la_liste_du_siege(self):
        self.entrer('Colis Express', 'mdp-siege')
        fausse = SimpleNamespace(
            execute=lambda *a, **k: [faux_colis()], )
        with patch.object(d, 'cassandra', return_value=fausse):
            r = self.client.get(reverse('colis'))
        self.assertContains(r, reverse('colis_supprimer', args=['CX-0000001']))
        self.assertContains(r, 'Ajouter un colis')


# ---------------------------------------------------------------
# Nouveautés : compteurs, statut du colis, agences
# ---------------------------------------------------------------
import json
import tempfile
from pathlib import Path


class CompteursTests(TestCase):
    def test_ajuster_stats(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / 'cache.json'
            fichier.write_text(json.dumps({
                'total': 10, 'livres': 4, 'non_livres': 6,
                'par_statut': {'DEPOT': 2, 'LIVRAISON': 4},
                'par_agence': {'AG-001': {'livres': 1, 'non_livres': 2}}}))
            with patch.object(d, 'FICHIER_CACHE', fichier):
                d.ajuster_stats(1, 'DEPOT', 'AG-001', False)       # ajout
                st = json.loads(fichier.read_text())
                self.assertEqual((st['total'], st['non_livres'], st['par_statut']['DEPOT']), (11, 7, 3))
                self.assertEqual(st['par_agence']['AG-001']['non_livres'], 3)
                d.ajuster_stats(-1, 'DEPOT', 'AG-001', False)      # suppression
                d.ajuster_stats(-1, 'DEPOT', 'AG-009', False)      # agence inconnue : pas d'erreur
                st = json.loads(fichier.read_text())
                self.assertEqual(st['total'], 9)
                self.assertGreaterEqual(st['par_agence']['AG-009']['non_livres'], 0)

    def test_sans_cache_rien_ne_casse(self):
        with patch.object(d, 'FICHIER_CACHE', Path('/inexistant/cache.json')):
            d.ajuster_stats(1, 'DEPOT', 'AG-001', False)


class StatutEtAgencesTests(Base):
    def test_changer_statut_agence_et_siege(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        with patch.object(d, 'changer_statut', return_value=True) as ch:
            r = self.client.post(reverse('colis_changer_statut', args=['CX-0000001']),
                                 {'statut': 'TRANSIT'})
        ch.assert_called_once_with('CX-0000001', 'TRANSIT', 'AG-001')
        self.assertRedirects(r, reverse('colis_detail', args=['CX-0000001']),
                             fetch_redirect_response=False)
        self.client.post(reverse('deconnexion'))
        self.entrer('Colis Express', 'mdp-siege')
        with patch.object(d, 'changer_statut', return_value=True) as ch:
            self.client.post(reverse('colis_changer_statut', args=['CX-0000001']),
                             {'statut': 'LIVRAISON'})
        ch.assert_called_once_with('CX-0000001', 'LIVRAISON', '')

    def test_statut_invalide_ou_non_connecte(self):
        with patch.object(d, 'changer_statut') as ch:
            r = self.client.post(reverse('colis_changer_statut', args=['CX-1']), {'statut': 'TRANSIT'})
            self.assertIn('/connexion/', r['Location'])
            self.entrer('Colis Express', 'mdp-siege')
            self.client.post(reverse('colis_changer_statut', args=['CX-1']), {'statut': 'PIRATE'})
        ch.assert_not_called()

    def test_page_detail_montre_les_boutons_de_statut(self):
        self.entrer('Colis Express', 'mdp-siege')
        lignes = {
            'colis_statut': faux_colis(),
            'evenements_par_colis': [SimpleNamespace(
                lamport=1, type_evenement='DEPOT', agence_code='AG-001',
                horodatage_terminal=datetime(2026, 11, 10, 9, 0), terminal_id='T-001-01')],
        }
        def execute(requete, *a, **k):
            return SimpleNamespace(one=lambda: lignes['colis_statut']) \
                if 'colis_statut' in requete else lignes['evenements_par_colis']
        with patch.object(d, 'cassandra', return_value=SimpleNamespace(execute=execute)):
            r = self.client.get(reverse('colis_detail', args=['CX-0000001']))
        for nom in ['Déposé', 'En transit', 'Arrivé en agence', 'Livré']:
            self.assertContains(r, nom)
        self.assertContains(r, reverse('colis_changer_statut', args=['CX-0000001']))

    def test_seul_le_siege_ajoute_ou_supprime_une_agence(self):
        self.entrer('Agence Centre 1', 'mdp-un')
        with patch.object(d, 'ajouter_agence') as aj, patch.object(d, 'supprimer_agence') as su:
            self.client.post(reverse('agence_ajouter'),
                             {'nom': 'X', 'region': 'Centre', 'mot_de_passe': 'abcdef'})
            self.client.post(reverse('agence_supprimer', args=['AG-002']))
        aj.assert_not_called(); su.assert_not_called()
        self.assertTrue(CompteAgence.objects.filter(code_agence='AG-002').exists())

    def test_siege_ajoute_une_agence_avec_son_compte(self):
        self.entrer('Colis Express', 'mdp-siege')
        with patch.object(d, 'ajouter_agence', return_value='AG-003') as aj:
            self.client.post(reverse('agence_ajouter'),
                             {'nom': 'Agence Nouvelle', 'region': 'Centre', 'mot_de_passe': 'secret1'})
        aj.assert_called_once_with('Agence Nouvelle', 'Centre')
        c = CompteAgence.objects.get(code_agence='AG-003')
        self.assertTrue(c.verifier_mot_de_passe('secret1'))
        # nouveau compte utilisable tout de suite
        self.client.post(reverse('deconnexion'))
        r = self.entrer('Agence Nouvelle', 'secret1')
        self.assertRedirects(r, reverse('tableau_agence'), fetch_redirect_response=False)

    def test_ajout_agence_refuse_si_donnees_mauvaises(self):
        self.entrer('Colis Express', 'mdp-siege')
        for donnees in [{'nom': '', 'region': 'Centre', 'mot_de_passe': 'abcdef'},
                        {'nom': 'A', 'region': 'Mars', 'mot_de_passe': 'abcdef'},
                        {'nom': 'A', 'region': 'Centre', 'mot_de_passe': 'abc'},
                        {'nom': 'agence centre 1', 'region': 'Centre', 'mot_de_passe': 'abcdef'}]:
            with patch.object(d, 'ajouter_agence') as aj:
                self.client.post(reverse('agence_ajouter'), donnees)
            aj.assert_not_called()

    def test_siege_supprime_agence_mais_pas_un_hub(self):
        self.entrer('Colis Express', 'mdp-siege')
        with patch.object(d, 'supprimer_agence') as su:
            self.client.post(reverse('agence_supprimer', args=['AG-001']))     # hub
        su.assert_not_called()
        with patch.object(d, 'supprimer_agence') as su:
            self.client.post(reverse('agence_supprimer', args=['AG-002']))
        su.assert_called_once_with('AG-002')
        self.assertFalse(CompteAgence.objects.filter(code_agence='AG-002').exists())

    def test_page_agences_montre_les_boutons(self):
        self.entrer('Colis Express', 'mdp-siege')
        r = self.client.get(reverse('agences'))
        self.assertContains(r, 'Ajouter une agence')
        self.assertContains(r, reverse('agence_supprimer', args=['AG-002']))
        self.assertNotContains(r, reverse('agence_supprimer', args=['AG-001']))   # hub

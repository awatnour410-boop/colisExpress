# core/urls.py : la liste de toutes les adresses du site
from django.urls import path

from . import views

urlpatterns = [
    path('', views.suivi_public, name='suivi_public'),
    path('tableau-de-bord/', views.tableau_bord, name='tableau_bord'),
    path('actualiser/', views.actualiser, name='actualiser'),
    path('colis/', views.liste_colis, name='colis'),
    path('colis/ajouter/', views.colis_ajouter, name='colis_ajouter'),   # avant <numero> !
    path('colis/<str:numero>/', views.colis_detail, name='colis_detail'),
    path('colis/<str:numero>/supprimer/', views.colis_supprimer, name='colis_supprimer'),
    path('colis/<str:numero>/statut/', views.colis_changer_statut, name='colis_changer_statut'),
    path('agences/', views.agences, name='agences'),
    path('agences/ajouter/', views.agence_ajouter, name='agence_ajouter'),   # avant <code> !
    path('agences/<str:code>/', views.agence_detail, name='agence_detail'),
    path('agences/<str:code>/supprimer/', views.agence_supprimer, name='agence_supprimer'),
    path('agence/tableau-de-bord/', views.tableau_agence, name='tableau_agence'),
    path('reseau/', views.reseau, name='reseau'),
    path('itineraires/', views.itineraires, name='itineraires'),
    path('statistiques/', views.statistiques, name='statistiques'),
    path('connexion/', views.connexion, name='connexion'),
    path('deconnexion/', views.deconnexion, name='deconnexion'),
]

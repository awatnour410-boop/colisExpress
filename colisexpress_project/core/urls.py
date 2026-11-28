# core/urls.py : la liste de toutes les adresses du site
from django.urls import path

from . import views

urlpatterns = [
    path('', views.suivi_public, name='suivi_public'),
    path('tableau-de-bord/', views.tableau_bord, name='tableau_bord'),
    path('actualiser/', views.actualiser, name='actualiser'),
    path('colis/', views.liste_colis, name='colis'),
    path('colis/<str:numero>/', views.colis_detail, name='colis_detail'),
    path('agences/', views.agences, name='agences'),
    path('agences/<str:code>/', views.agence_detail, name='agence_detail'),
    path('reseau/', views.reseau, name='reseau'),
    path('itineraires/', views.itineraires, name='itineraires'),
    path('statistiques/', views.statistiques, name='statistiques'),
    path("connexion/", views.connexion, name="connexion"),
]

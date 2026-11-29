# core/contexte.py : met le compte connecté à disposition de tous les templates
# (menu, bouton « Se connecter » / « Mon espace », nom en haut à droite...).

from .acces import accueil_du_compte


def compte(request):
    c = request.session.get('compte')
    if not c:
        return {'compte': None}
    return {'compte': c, 'accueil_compte': accueil_du_compte(c)}

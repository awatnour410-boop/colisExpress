// itineraires.js : affiche le trajet entre deux agences
// ATTENTION : ces trajets sont des EXEMPLES écrits à l'avance.
// Plus tard, c'est l'API (Neo4j + algorithme de Dijkstra) qui calculera le vrai trajet.

const TRAJETS = {
    'Lyon|Paris':       { agences: ['Paris', 'Lyon'],             km: 465, duree: '5 h 30' },
    'Marseille|Paris':  { agences: ['Paris', 'Lyon', 'Marseille'], km: 660, duree: '8 h 20' },
    'Lyon|Marseille':   { agences: ['Lyon', 'Marseille'],         km: 315, duree: '3 h 40' },
    'Lille|Paris':      { agences: ['Lille', 'Paris'],            km: 225, duree: '2 h 45' },
    'Paris|Toulouse':   { agences: ['Paris', 'Lyon', 'Toulouse'], km: 780, duree: '9 h 30' }
};

const formulaire = document.getElementById('formItineraire');
const zone = document.getElementById('resultat');

formulaire.addEventListener('submit', function (e) {
    e.preventDefault();

    const depart = document.getElementById('depart').value;
    const arrivee = document.getElementById('arrivee').value;

    if (depart === arrivee) {
        zone.innerHTML = '<p class="vide">Choisissez deux agences différentes.</p>';
        return;
    }

    // La clé est triée par ordre alphabétique : Paris→Lyon et Lyon→Paris donnent la même clé
    const cle = [depart, arrivee].sort().join('|');
    const trajet = TRAJETS[cle];

    if (!trajet) {
        zone.innerHTML = '<p class="vide">Pas de trajet d\'exemple pour ce couple. L\'API le calculera.</p>';
        return;
    }

    // Si l'utilisateur va dans l'autre sens, on inverse la liste des étapes
    let etapes = trajet.agences.slice();
    if (etapes[0] !== depart) etapes.reverse();

    const liste = etapes.map(function (nom) { return '<li>' + nom + '</li>'; }).join('');

    zone.innerHTML =
        '<h3><i class="fa-solid fa-circle-check"></i> Itinéraire optimal trouvé</h3>' +
        '<p><b>Trajet :</b> ' + etapes.join(' → ') + '</p>' +
        '<div class="chiffres">' +
            '<div><span>Distance estimée</span><strong>' + trajet.km + ' km</strong></div>' +
            '<div><span>Temps estimé</span><strong>' + trajet.duree + '</strong></div>' +
        '</div>' +
        '<ul class="historique">' + liste + '</ul>';
});
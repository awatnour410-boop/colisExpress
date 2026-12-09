// suivi.js : recherche publique d'un colis par son numéro
const donnees = JSON.parse(document.getElementById('donneesColis').textContent);
const formulaire = document.getElementById('formSuivi');
const zone = document.getElementById('resultat');

formulaire.addEventListener('submit', function (e) {
    e.preventDefault();

    const numero = document.getElementById('numero').value.trim().toUpperCase();
    const colis = donnees.find(function (c) { return c.numero === numero; });

    if (!colis) {
        zone.innerHTML = '<p class="vide"><i class="fa-solid fa-circle-xmark"></i> Aucun colis trouvé avec ce numéro.</p>';
        return;
    }

    const noms = ['Colis accepté', 'En transit', 'Livré'];
    const etapes = noms.map(function (nom, i) {
        const fait = colis.etape >= i + 1 ? 'fait' : '';
        return '<div class="etape ' + fait + '"><div class="rond"><i class="fa-solid fa-check"></i></div>' + nom + '</div>';
    }).join('');

    const historique = colis.evenements.map(function (ev) {
        return '<li><small>' + ev.date + '</small>' + ev.texte + '</li>';
    }).join('');

    zone.innerHTML =
        '<div class="statut-ligne"><strong>' + colis.numero + '</strong>' +
        '<span class="badge badge-' + colis.classe + '">' + colis.statut + '</span></div>' +
        '<div class="etapes">' + etapes + '</div>' +
        '<h3 style="margin-top:20px;">Historique des événements</h3>' +
        '<ul class="historique">' + historique + '</ul>';
});
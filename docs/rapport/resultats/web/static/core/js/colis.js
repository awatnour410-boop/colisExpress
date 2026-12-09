// colis.js : recherche, filtre et ajout d'un colis (démonstration)
const recherche = document.getElementById('recherche');
const filtre = document.getElementById('filtreStatut');
const corps = document.querySelector('#tableColis tbody');

function filtrer() {
    const texte = recherche.value.trim().toLowerCase();
    const statut = filtre.value;
    corps.querySelectorAll('tr').forEach(function (ligne) {
        const texteOk = ligne.cells[0].textContent.toLowerCase().includes(texte);
        const statutOk = statut === '' || ligne.dataset.statut === statut;
        ligne.style.display = (texteOk && statutOk) ? '' : 'none';
    });
}
recherche.addEventListener('input', filtrer);
filtre.addEventListener('change', filtrer);

const fenetre = document.getElementById('modalColis');
const formulaire = document.getElementById('formColis');
document.getElementById('btnNouveau').addEventListener('click', function () { fenetre.showModal(); });
document.getElementById('btnAnnuler').addEventListener('click', function () { fenetre.close(); });

formulaire.addEventListener('submit', function (e) {
    e.preventDefault();
    const numero = 'COL-2025-' + String(corps.rows.length + 1).padStart(3, '0');
    const ligne = corps.insertRow(0);
    ligne.dataset.statut = 'En agence';
    ligne.insertCell().textContent = numero;
    ligne.insertCell().textContent = document.getElementById('expediteur').value;
    ligne.insertCell().textContent = document.getElementById('destinataire').value;
    ligne.insertCell().innerHTML = '<span class="badge badge-orange">En agence</span>';
    ligne.insertCell().textContent = new Date().toLocaleDateString('fr-FR');
    ligne.insertCell().textContent = '—';
    formulaire.reset();
    fenetre.close();
});
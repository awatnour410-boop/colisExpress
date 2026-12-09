// agences.js : ajouter, modifier, désactiver une agence (démonstration)
const corps = document.querySelector('#tableAgences tbody');
const fenetre = document.getElementById('modalAgence');
const formulaire = document.getElementById('formAgence');
const titre = document.getElementById('titreModal');
const champNom = document.getElementById('nom');
const champVille = document.getElementById('ville');

let ligneEnCours = null;   // ligne modifiée (null = on ajoute une nouvelle agence)

function badge(active) {
    return active
        ? '<span class="badge badge-vert">Active</span>'
        : '<span class="badge badge-gris">Inactive</span>';
}

// Désactive ou réactive une agence (jamais de suppression, voir cahier F8)
function basculer(ligne) {
    const estActive = ligne.dataset.active === '1';
    ligne.dataset.active = estActive ? '0' : '1';
    ligne.cells[3].innerHTML = badge(!estActive);
    const bouton = ligne.querySelector('.btn-statut');
    bouton.title = estActive ? 'Réactiver' : 'Désactiver';
    bouton.innerHTML = estActive
        ? '<i class="fa-solid fa-rotate-left"></i>'
        : '<i class="fa-solid fa-ban"></i>';
}

// Un seul écouteur pour tous les boutons du tableau
corps.addEventListener('click', function (e) {
    const bouton = e.target.closest('button');
    if (!bouton) return;
    const ligne = bouton.closest('tr');

    if (bouton.classList.contains('btn-statut')) {
        basculer(ligne);
    }
    if (bouton.classList.contains('btn-modifier')) {
        ligneEnCours = ligne;
        titre.textContent = 'Modifier l\'agence';
        champNom.value = ligne.cells[1].textContent;
        champVille.value = ligne.cells[2].textContent;
        fenetre.showModal();
    }
});

document.getElementById('btnAjouter').addEventListener('click', function () {
    ligneEnCours = null;
    titre.textContent = 'Ajouter une agence';
    formulaire.reset();
    fenetre.showModal();
});
document.getElementById('btnAnnuler').addEventListener('click', function () { fenetre.close(); });

formulaire.addEventListener('submit', function (e) {
    e.preventDefault();

    if (ligneEnCours) {
        // Modification
        ligneEnCours.cells[1].textContent = champNom.value;
        ligneEnCours.cells[2].textContent = champVille.value;
    } else {
        // Nouvelle agence en bas du tableau
        const code = 'AG-' + String(corps.rows.length + 1).padStart(3, '0');
        const ligne = corps.insertRow();
        ligne.dataset.active = '1';
        ligne.insertCell().textContent = code;
        ligne.insertCell().textContent = champNom.value;
        ligne.insertCell().textContent = champVille.value;
        ligne.insertCell().innerHTML = badge(true);
        ligne.insertCell().innerHTML =
            '<button class="action btn-modifier" title="Modifier"><i class="fa-solid fa-pen"></i></button>' +
            '<button class="action danger btn-statut" title="Désactiver"><i class="fa-solid fa-ban"></i></button>';
    }
    fenetre.close();
});
// gestion.js : boutons « Ajouter un colis » (fenêtre) et « Supprimer » (confirmation)

// <button data-ouvrir="dlgAjout"> ouvre la fenêtre <dialog id="dlgAjout">
document.querySelectorAll('[data-ouvrir]').forEach(function (bouton) {
    bouton.addEventListener('click', function () {
        const fenetre = document.getElementById(bouton.dataset.ouvrir);
        if (fenetre) { fenetre.showModal(); }
    });
});

// <button data-fermer> ferme la fenêtre dans laquelle il se trouve
document.querySelectorAll('dialog [data-fermer]').forEach(function (bouton) {
    bouton.addEventListener('click', function () {
        bouton.closest('dialog').close();
    });
});

// <form data-confirmer="Question ?"> : on demande avant d'envoyer
document.querySelectorAll('form[data-confirmer]').forEach(function (formulaire) {
    formulaire.addEventListener('submit', function (e) {
        if (!confirm(formulaire.dataset.confirmer)) { e.preventDefault(); }
    });
});

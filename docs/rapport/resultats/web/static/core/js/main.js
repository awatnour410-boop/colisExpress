// main.js : code commun à toutes les pages
// Le bouton ☰ ouvre et ferme le menu latéral sur téléphone
const bouton = document.getElementById('menuBtn');
const menu = document.getElementById('sidebar');

if (bouton && menu) {
    bouton.addEventListener('click', function () {
        menu.classList.toggle('ouvert');
    });
}
// statistiques.js : les 3 graphiques (données d'exemple, remplacées plus tard par l'API)

// 1) Colis par mois : barres verticales
new Chart(document.getElementById('graphMois'), {
    type: 'bar',
    data: {
        labels: ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin'],
        datasets: [{ data: [180000, 210000, 240000, 260000, 290000, 320000], backgroundColor: '#1d6df2' }]
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }
});

// 2) Top 5 des agences : barres horizontales
new Chart(document.getElementById('graphAgences'), {
    type: 'bar',
    data: {
        labels: ['Paris', 'Lyon', 'Marseille', 'Toulouse', 'Lille'],
        datasets: [{ data: [98000, 76000, 64000, 52000, 41000], backgroundColor: '#1d6df2' }]
    },
    options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } }
    }
});

// 3) Taux de livraison : anneau (98,5 % livrés)
new Chart(document.getElementById('graphTaux'), {
    type: 'doughnut',
    data: {
        labels: ['Livrés', 'Non livrés'],
        datasets: [{ data: [98.5, 1.5], backgroundColor: ['#1fa971', '#e1e7f0'] }]
    },
    options: { responsive: true, maintainAspectRatio: false, cutout: '65%' }
});
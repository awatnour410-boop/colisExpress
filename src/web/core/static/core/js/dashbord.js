// dashboard.js : graphique "Activité des colis" (données d'exemple)
new Chart(document.getElementById('graphiqueActivite'), {
    type: 'line',
    data: {
        labels: ['Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim'],
        datasets: [{
            label: 'Colis',
            data: [130000, 160000, 175000, 200000, 225000, 245000, 310000],
            borderColor: '#1d6df2',
            backgroundColor: 'rgba(29, 109, 242, 0.1)',
            fill: true,
            tension: 0.3
        }]
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }
});
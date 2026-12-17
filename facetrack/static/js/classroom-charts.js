const studentCharts = JSON.parse(document.querySelector("#classroom-chart-data").textContent);
for (const canvas of document.querySelectorAll("[data-classroom-chart]")) {
  const series = studentCharts[canvas.dataset.classroomChart];
  new Chart(canvas, {
    type: "bar",
    data: {
      labels: Object.keys(series),
      datasets: [{ label: "Có mặt", data: Object.values(series), backgroundColor: "#245df2" }],
    },
    options: { scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
  });
}

const clock = document.querySelector("[data-report-clock]");
if (clock) {
  const formatter = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", dateStyle: "full", timeStyle: "medium",
  });
  function updateClock() {
    const now = new Date();
    clock.dateTime = now.toISOString();
    clock.textContent = formatter.format(now);
  }
  updateClock();
  setInterval(updateClock, 1000);
}

const payload = document.getElementById("dashboard-chart-data");
if (payload && window.Chart) {
  const data = JSON.parse(payload.textContent);
  const styles = {
    check_in: ["Check-in", "#147d71"],
    late: ["Đi muộn", "#cd631e"],
    early_leave: ["Về sớm", "#6948ab"],
    absent: ["Vắng mặt", "#ba3f48"],
    missing_check_out: ["Thiếu Check-out", "#8c6612"],
  };
  document.querySelectorAll("[data-report-chart]").forEach((canvas) => {
    const report = data[canvas.dataset.reportChart];
    new window.Chart(canvas, {
      type: "bar",
      data: {
        labels: report.labels.map((value) => value.slice(5)),
        datasets: Object.entries(report.series).map(([key, values]) => ({
          label: styles[key][0],
          backgroundColor: styles[key][1],
          data: values,
          borderRadius: 3,
        })),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        plugins: { legend: { position: "bottom" } },
      },
    });
  });
}

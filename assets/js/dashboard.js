import { Legend } from "chart.js";
import { Chart, chartDuration, chartTheme } from "./charts.js";

Chart.register(Legend);

const canvas = document.getElementById("dashboard-category-chart");
const dataNode = document.getElementById("dashboard-chart-data");
const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
const scale = new Intl.NumberFormat("en-PK", {notation: "compact", maximumFractionDigits: 1});
let chart;
let pageActive = true;

function drawChart() {
  if (!pageActive || !canvas || !dataNode) {
    return;
  }
  const tokens = chartTheme();
  const payload = JSON.parse(dataNode.textContent);
  const colors = [tokens.getPropertyValue("--app-secondary").trim(), tokens.getPropertyValue("--app-primary").trim()];
  if (chart) {
    chart.stop();
    chart.data.datasets.forEach((dataset, index) => {
      dataset.borderColor = colors[index];
      dataset.backgroundColor = index === 0 ? "transparent" : colors[index];
    });
    chart.options.font = {family: Chart.defaults.font.family};
    chart.options.color = Chart.defaults.color;
    chart.options.animation = preference.matches ? false : {duration: chartDuration()};
    chart.update("none");
    return;
  }
  chart = new Chart(canvas, {
    type: "bar",
    data: {
      labels: payload.labels,
      datasets: payload.series.map((series, index) => ({
        label: `${series.label} (${index === 0 ? "outline" : "solid"})`,
        data: series.amounts_minor,
        backgroundColor: index === 0 ? "transparent" : colors[index],
        borderColor: colors[index], borderWidth: index === 0 ? 2 : 1, borderSkipped: false,
      })),
    },
    options: {
      indexAxis: "y", responsive: true, maintainAspectRatio: false,
      animation: preference.matches ? false : {duration: chartDuration()},
      scales: {
        x: {beginAtZero: true, title: {display: true, text: payload.currency}, ticks: {callback: value => scale.format(value / 100)}},
        y: {grid: {display: false}, ticks: {callback(value) {
          const label = this.getLabelForValue(value);
          const limit = this.chart.width < 480 ? 18 : 28;
          return label.length > limit ? `${label.slice(0, limit - 1)}…` : label;
        }}},
      },
      plugins: {tooltip: {callbacks: {label: context => `${payload.series[context.datasetIndex].label}: ${payload.series[context.datasetIndex].formatted_amounts[context.dataIndex]}`}}},
    },
  });
}

function connect() {
  pageActive = true;
  preference.addEventListener("change", drawChart);
  document.addEventListener("planner:themechange", drawChart);
  document.fonts.ready.then(drawChart);
}

connect();
window.addEventListener("pageshow", connect);
window.addEventListener("pagehide", () => {
  pageActive = false;
  preference.removeEventListener("change", drawChart);
  document.removeEventListener("planner:themechange", drawChart);
  chart?.destroy();
  chart = undefined;
});

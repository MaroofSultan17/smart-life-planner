import { Chart, BarController, BarElement, CategoryScale, LinearScale, Tooltip } from "chart.js";
import { animate } from "motion/mini";

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

const form = document.querySelector("[data-trip-form]");
const profilesNode = document.getElementById("trip-profiles");
if (form && profilesNode) {
  const profiles = JSON.parse(profilesNode.textContent);
  const names = ["destination", "departure_city", "tier", "transport", "stay"];
  const originalOptions = new Map(names.map(name => [name, [...form.elements[name].options].map(option => ({value: option.value, label: option.textContent}))]));
  const keys = {destination: "destination_id"};
  function updateChoices(start) {
    let candidates = profiles;
    for (let index = 0; index < names.length; index += 1) {
      const name = names[index];
      const select = form.elements[name];
      const key = keys[name] || name;
      if (index >= start) {
        const allowed = new Set(candidates.map(profile => String(profile[key])));
        const previous = select.value;
        select.replaceChildren(...originalOptions.get(name).filter(option => allowed.has(option.value)).map(option => new Option(option.label, option.value)));
        if (allowed.has(previous)) {
          select.value = previous;
        }
        select.dispatchEvent(new Event("input", {bubbles: true}));
      }
      candidates = candidates.filter(profile => String(profile[key]) === select.value);
    }
  }
  names.forEach((name, index) => form.elements[name].addEventListener("change", () => updateChoices(index + 1)));
  // Keep bound invalid input intact; filter dependents after the user changes a selection.
  if (profiles.length && !document.querySelector("[data-error-summary]")) {
    updateChoices(0);
  }
}

const canvas = document.getElementById("trip-cost-chart");
const dataNode = document.getElementById("trip-chart-data");
const result = document.querySelector("[data-trip-estimate]");
const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
let chart;
let resultAnimation;
let pageActive = true;
const amountScale = new Intl.NumberFormat("en-PK", {notation: "compact", maximumFractionDigits: 1});

function drawChart() {
  if (!canvas || !dataNode || chart || !pageActive) {
    return;
  }
  const payload = JSON.parse(dataNode.textContent);
  const tokens = getComputedStyle(document.documentElement);
  const body = getComputedStyle(document.body);
  const duration = parseFloat(tokens.getPropertyValue("--app-motion-duration-short")) || 160;
  Chart.defaults.font.family = body.fontFamily;
  Chart.defaults.color = body.color;
  chart = new Chart(canvas, {
    type: "bar",
    data: {labels: payload.labels, datasets: [{
      label: "Estimated cost (PKR)", data: payload.amounts_minor,
      backgroundColor: payload.labels.map((_, index) => tokens.getPropertyValue(index === payload.labels.length - 1 ? "--app-accent" : "--app-primary").trim()),
      borderRadius: 4,
    }]},
    options: {
      indexAxis: "y", responsive: true, maintainAspectRatio: false,
      animation: preference.matches ? false : {duration},
      scales: {
        x: {beginAtZero: true, title: {display: true, text: "Estimated PKR"}, ticks: {callback: value => amountScale.format(value / 100)}},
        y: {grid: {display: false}},
      },
      plugins: {tooltip: {callbacks: {label: context => payload.formatted_amounts[context.dataIndex]}}},
    },
  });
}

if (result) {
  const duration = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--app-motion-duration-short")) / 1000 || 0.16;
  if (!preference.matches) {
    resultAnimation = animate(result, {opacity: [0.9, 1]}, {duration});
  }
  document.getElementById("estimate-heading").focus();
}

preference.addEventListener("change", () => {
  resultAnimation?.cancel();
  if (chart) {
    const duration = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--app-motion-duration-short")) || 160;
    chart.options.animation = preference.matches ? false : {duration};
    chart.update("none");
  }
});
document.fonts.ready.then(drawChart);
window.addEventListener("pagehide", () => {
  pageActive = false;
  chart?.destroy();
  chart = null;
  resultAnimation?.cancel();
});
window.addEventListener("pageshow", () => {
  pageActive = true;
  document.fonts.ready.then(drawChart);
});

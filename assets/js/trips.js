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

const result = document.querySelector("[data-trip-estimate]");
const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
const charts = new Map();
let resultAnimation;
let pageActive = true;
const amountScale = new Intl.NumberFormat("en-PK", {notation: "compact", maximumFractionDigits: 1});
// canvas id, data id, value-axis title, token for each bar index
const chartSpecs = [
  ["trip-cost-chart", "trip-chart-data", "Estimated PKR", (index, count) => index === count - 1 ? "--app-accent" : "--app-primary"],
  ["trip-compare-chart", "trip-compare-data", "Total PKR", index => ["--app-accent", "--app-primary"][index] || "--app-secondary"],
];

function chartDuration() {
  return parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--app-motion-duration-short")) || 160;
}

function drawCharts() {
  if (!pageActive) {
    return;
  }
  const tokens = getComputedStyle(document.documentElement);
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = getComputedStyle(document.body).color;
  for (const [canvasId, dataId, axisTitle, colorFor] of chartSpecs) {
    const canvas = document.getElementById(canvasId);
    const dataNode = document.getElementById(dataId);
    if (!canvas || !dataNode || charts.has(canvasId)) {
      continue;
    }
    const payload = JSON.parse(dataNode.textContent);
    charts.set(canvasId, new Chart(canvas, {
      type: "bar",
      data: {labels: payload.labels, datasets: [{
        label: axisTitle, data: payload.amounts_minor,
        backgroundColor: payload.labels.map((_, index) => tokens.getPropertyValue(colorFor(index, payload.labels.length)).trim()),
        borderRadius: 4,
      }]},
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false,
        animation: preference.matches ? false : {
          duration: chartDuration() * 4, easing: "easeOutQuart",
          // Bars grow one after another on first draw only.
          delay: context => context.type === "data" && context.mode === "default" ? context.dataIndex * 60 : 0,
        },
        onHover: (_, active) => linkRows(canvasId, active[0]?.index),
        scales: {
          x: {beginAtZero: true, title: {display: true, text: axisTitle}, ticks: {callback: value => amountScale.format(value / 100)}},
          y: {grid: {display: false}},
        },
        plugins: {tooltip: {callbacks: {label: context => payload.formatted_amounts[context.dataIndex]}}},
      },
    }));
  }
}

if (result && form) {
  const duration = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--app-motion-duration-short")) / 1000 || 0.16;
  if (!preference.matches) {
    resultAnimation = animate(result, {opacity: [0.9, 1]}, {duration});
  }
  document.getElementById("estimate-heading").focus();
}

preference.addEventListener("change", () => {
  resultAnimation?.cancel();
  for (const chart of charts.values()) {
    chart.options.animation = preference.matches ? false : {duration: chartDuration() * 4, easing: "easeOutQuart"};
    chart.update("none");
  }
});
document.fonts.ready.then(drawCharts);
window.addEventListener("pagehide", () => {
  pageActive = false;
  charts.forEach(chart => chart.destroy());
  charts.clear();
  resultAnimation?.cancel();
});
window.addEventListener("pageshow", () => {
  pageActive = true;
  document.fonts.ready.then(drawCharts);
});

// Linked comparison: hovering or focusing a table row highlights its chart bar, and back.
function linkRows(canvasId, index) {
  if (canvasId !== "trip-compare-chart") {
    return;
  }
  for (const row of document.querySelectorAll("#trip-compare-table [data-chart-index]")) {
    row.classList.toggle("is-linked", Number(row.dataset.chartIndex) === index);
  }
}
for (const row of document.querySelectorAll("#trip-compare-table [data-chart-index]")) {
  const index = Number(row.dataset.chartIndex);
  const show = () => {
    const chart = charts.get("trip-compare-chart");
    linkRows("trip-compare-chart", index);
    if (chart) {
      const active = [{datasetIndex: 0, index}];
      chart.setActiveElements(active);
      chart.tooltip.setActiveElements(active, {x: 0, y: 0});
      chart.update();
    }
  };
  const hide = () => {
    const chart = charts.get("trip-compare-chart");
    linkRows("trip-compare-chart", -1);
    if (chart) {
      chart.setActiveElements([]);
      chart.tooltip.setActiveElements([], {x: 0, y: 0});
      chart.update();
    }
  };
  row.addEventListener("mouseenter", show);
  row.addEventListener("mouseleave", hide);
  row.addEventListener("focusin", show);
  row.addEventListener("focusout", hide);
}

// Budget meter fills in after its panel appears; the verdict badge gives a small pop.
function animateFeedback() {
  if (preference.matches) {
    return;
  }
  const seconds = chartDuration() / 1000;
  for (const meter of document.querySelectorAll("[data-budget-meter]")) {
    const fill = getComputedStyle(meter).getPropertyValue("--fill").trim() || "0";
    animate(meter.querySelector(".budget-meter-fill"), {transform: ["scaleX(0)", `scaleX(${fill})`]}, {duration: seconds * 5, delay: seconds * 1.5, ease: [0.2, 0.7, 0.2, 1]});
  }
  for (const badge of document.querySelectorAll(".estimate-meta .verdict, [data-alternatives] .verdict")) {
    animate(badge, {transform: ["scale(0.9)", "scale(1)"], opacity: [0, 1]}, {duration: seconds * 2, delay: seconds * 3});
  }
}
animateFeedback();

// Form helpers: +/- steppers for whole numbers and a live, non-money trip summary.
if (form) {
  const summary = form.querySelector("[data-trip-summary]");
  const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
  const updateSummary = () => {
    const days = Number(form.elements.days.value);
    const travellers = Number(form.elements.travellers.value);
    if (summary && Number.isInteger(days) && days > 0 && Number.isInteger(travellers) && travellers > 0) {
      summary.textContent = `${plural(days, "day")} · ${plural(days - 1, "night")} · ${plural(travellers, "traveller")}`;
    } else if (summary) {
      summary.textContent = "";
    }
  };
  for (const name of ["travellers", "days"]) {
    const input = form.elements[name];
    const wrapper = document.createElement("div");
    wrapper.className = "number-stepper";
    input.replaceWith(wrapper);
    const label = input.labels[0]?.textContent.trim().toLowerCase() || name;
    const makeButton = (step, symbol) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "stepper-button";
      button.textContent = symbol;
      button.setAttribute("aria-label", `${step > 0 ? "Increase" : "Decrease"} ${label}`);
      button.addEventListener("click", () => {
        const next = (Number(input.value) || 0) + step;
        input.value = String(Math.min(Number(input.max), Math.max(Number(input.min), next)));
        input.dispatchEvent(new Event("input", {bubbles: true}));
      });
      return button;
    };
    const minus = makeButton(-1, "−");
    const plus = makeButton(1, "+");
    wrapper.append(minus, input, plus);
    const sync = () => {
      const value = Number(input.value);
      minus.disabled = value <= Number(input.min);
      plus.disabled = value >= Number(input.max);
      updateSummary();
    };
    input.addEventListener("input", sync);
    sync();
  }
}

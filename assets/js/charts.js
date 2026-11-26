import { Chart, BarController, BarElement, CategoryScale, LinearScale, Tooltip } from "chart.js";

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

export { Chart };

export function chartDuration() {
  return parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--app-motion-duration-short")) || 160;
}

export function chartTheme() {
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = getComputedStyle(document.body).color;
  return getComputedStyle(document.documentElement);
}

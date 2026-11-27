// Short guided tour of the main menu, built on Bootstrap popovers (no extra library).
// Starts once on the Dashboard for a new user in this browser; "Take the tour" restarts it.
(() => {
const header = document.querySelector("[data-tour-user]");
const STEPS = [
  ["Dashboard", "Dashboard", "Your selected month at a glance: funds, spending, refunds and what is left."],
  ["Funds", "Funds", "Start here. Set your opening amount, then record money you actually receive."],
  ["Budgets", "Budgets", "Create a month and plan each category. Add expenses and refunds inside the month. The optional allocation helper suggests needs, wants and savings targets."],
  ["Trips", "Trips", "Plan a trip in Pakistan from a budget. See every cost, the verdict and alternatives that fit, then save it."],
  ["Reports", "Reports", "Every PDF you download, for trips and budget months, is kept here."],
  ["Settings", "Settings", "Change your password and the currency used for new money records."],
  ["Take the tour", "That is everything", "Open this tour again any time from here."],
];

function navLink(text) {
  return [...document.querySelectorAll("#main-nav a, #main-nav button")].find(
    (element) => element.textContent.trim() === text,
  );
}

function openMenu() {
  const menu = document.getElementById("main-nav");
  if (menu && getComputedStyle(document.querySelector("[data-bs-target='#main-nav']")).display !== "none") {
    window.bootstrap.Collapse.getOrCreateInstance(menu, { toggle: false }).show();
  }
}

function startTour() {
  const steps = STEPS.map(([text, title, body]) => ({ target: navLink(text), title, body })).filter(
    (step) => step.target,
  );
  let index = 0;
  let popover = null;

  function close(done) {
    popover?.dispose();
    popover = null;
    document.removeEventListener("keydown", onKey);
    if (done) {
      try {
        localStorage.setItem(storageKey, "done");
      } catch {
        // Private mode or blocked storage: the tour simply shows again next time.
      }
    }
  }

  function onKey(event) {
    if (event.key === "Escape") close(true);
  }

  function show() {
    popover?.dispose();
    const step = steps[index];
    const content = document.createElement("div");
    const text = document.createElement("p");
    text.className = "mb-2";
    text.textContent = step.body;
    const actions = document.createElement("div");
    actions.className = "d-flex gap-2 align-items-center";
    const counter = document.createElement("span");
    counter.className = "small text-body-secondary me-auto";
    counter.textContent = `${index + 1} of ${steps.length}`;
    actions.append(counter);
    const button = (label, style, action) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = `btn btn-sm ${style}`;
      element.textContent = label;
      element.addEventListener("click", action);
      actions.append(element);
      return element;
    };
    button("Skip", "btn-link", () => close(true));
    if (index > 0) button("Back", "btn-outline-secondary", () => { index -= 1; show(); });
    const next = index < steps.length - 1
      ? button("Next", "btn-primary", () => { index += 1; show(); })
      : button("Finish", "btn-primary", () => close(true));
    content.append(text, actions);
    step.target.scrollIntoView({ block: "nearest" });
    popover = new window.bootstrap.Popover(step.target, {
      title: step.title,
      content,
      html: true,
      trigger: "manual",
      placement: "bottom",
      customClass: "tour-popover",
    });
    popover.show();
    next.focus();
  }

  document.addEventListener("keydown", onKey);
  openMenu();
  if (steps.length) show();
}

const storageKey = header ? `slp-tour-${header.dataset.tourUser}` : "";
if (header && window.bootstrap) {
  document.querySelector("[data-tour-start]")?.addEventListener("click", startTour);
  let seen = "done";
  try {
    seen = localStorage.getItem(storageKey);
  } catch {
    // Storage unavailable: do not auto-start, the button still works.
  }
  if (!seen && header.dataset.tourAuto === "1") startTour();
}
})();

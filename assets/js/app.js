const forms = document.querySelectorAll("[data-account-form], [data-trip-form], [data-save-form]");

function inputMessage(input) {
  if (input.validity.valueMissing) {
    const label = input.labels[0]?.textContent.trim().toLowerCase() || "a value";
    return `${input.tagName === "SELECT" ? "Choose" : "Enter"} ${label}.`;
  }
  if (input.validity.typeMismatch) {
    return "Enter a valid email address, such as you@example.com.";
  }
  if (input.validity.badInput || input.validity.stepMismatch) {
    return "Enter a whole number.";
  }
  if (input.validity.rangeUnderflow || input.validity.rangeOverflow) {
    return `Enter a value between ${input.min} and ${input.max}.`;
  }
  if (input.validity.patternMismatch) {
    return "Use a plain amount with up to two decimal places, such as 1234.50.";
  }
  if (input.minLength > 0 && input.value.length < input.minLength) {
    return `Use at least ${input.minLength} characters.`;
  }
  if (input.maxLength > 0 && input.value.length > input.maxLength) {
    return `Use no more than ${input.maxLength} characters.`;
  }
  if (input.dataset.passwordMatch && input.value !== document.getElementById(input.dataset.passwordMatch).value) {
    return "Passwords do not match. Enter the same password in both fields.";
  }
  return "";
}

for (const button of document.querySelectorAll("[data-password-toggle]")) {
  const input = document.getElementById(button.getAttribute("aria-controls"));
  const label = button.getAttribute("aria-label");
  button.hidden = false;
  button.addEventListener("click", () => {
    const visible = input.type === "password";
    input.type = visible ? "text" : "password";
    button.setAttribute("aria-pressed", String(visible));
    button.setAttribute("aria-label", visible ? label.replace("Show ", "Hide ") : label);
    button.title = button.getAttribute("aria-label");
  });
}

for (const form of forms) {
  const submit = form.querySelector("button[type=submit]");
  submit.dataset.originalLabel = submit.querySelector("[data-submit-label]").textContent;
  const inputs = [...form.querySelectorAll("input:not([type=hidden]), select")];
  const validators = inputs.map(input => {
    const error = document.getElementById(input.id + "_error");
    const initialError = error.textContent.trim();
    const initialValue = input.value;
    const descriptions = new Set((input.getAttribute("aria-describedby") || "").split(" ").filter(Boolean));
    descriptions.add(error.id);
    input.setAttribute("aria-describedby", [...descriptions].join(" "));
    const validate = () => {
      const message = initialError && input.value === initialValue ? initialError : inputMessage(input);
      error.textContent = message;
      input.setAttribute("aria-invalid", String(Boolean(message)));
      input.dataset.validated = "true";
      return !message;
    };
    input.addEventListener("blur", validate);
    input.addEventListener("input", () => {
      if (input.dataset.validated || initialError) {
        validate();
      }
    });
    if (input.dataset.passwordMatch) {
      document.getElementById(input.dataset.passwordMatch).addEventListener("input", () => {
        if (input.dataset.validated) {
          validate();
        }
      });
    }
    return validate;
  });
  form.noValidate = true;
  form.addEventListener("submit", event => {
    const valid = validators.map(validate => validate()).every(Boolean);
    if (!valid) {
      event.preventDefault();
      form.querySelector("[data-client-errors]").textContent = "Check the highlighted fields before continuing.";
      form.querySelector('[aria-invalid="true"]').focus();
      return;
    }
    form.querySelector("[data-client-errors]").textContent = "";
    form.setAttribute("aria-busy", "true");
    submit.disabled = true;
    submit.querySelector("[data-submit-label]").textContent = form.dataset.pendingLabel;
    submit.querySelector("[data-button-loader]").hidden = false;
    submit.querySelector("[data-submit-arrow]").hidden = true;
    const status = form.nextElementSibling;
    status.querySelector("[data-submit-indicator]").hidden = false;
    status.querySelector("[data-submit-message]").textContent = form.dataset.pendingLabel;
  });
}

window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("[data-password-toggle]")) {
    if (button.getAttribute("aria-pressed") === "true") {
      button.click();
    }
  }
  for (const form of forms) {
    form.removeAttribute("aria-busy");
    const submit = form.querySelector("button[type=submit]");
    submit.disabled = submit.hasAttribute("data-unavailable");
    submit.querySelector("[data-submit-label]").textContent = submit.dataset.originalLabel;
    submit.querySelector("[data-button-loader]").hidden = true;
    submit.querySelector("[data-submit-arrow]").hidden = false;
    form.nextElementSibling.querySelector("[data-submit-indicator]").hidden = true;
    form.nextElementSibling.querySelector("[data-submit-message]").textContent = "";
  }
});

document.querySelector("[data-error-summary]")?.focus();

const siteHeader = document.querySelector("[data-site-header]");
if (siteHeader) {
  const markScrolled = () => siteHeader.classList.toggle("is-scrolled", window.scrollY > 8);
  window.addEventListener("scroll", markScrolled, {passive: true});
  markScrolled();
}

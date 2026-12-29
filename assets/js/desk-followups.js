(() => {
  "use strict";
  const field = document.getElementById("ry-points");
  if (field) {
    const control = field.closest("[data-ry-controls]");
    const buttons = [...control.querySelectorAll("[data-ry-price]")];
    const output = document.getElementById("ry-gap");
    const quote = document.getElementById("ry-quote");
    function display() {
      const points = Number(field.value) / 100;
      const fx = 1335.4 / (1335.4 + points);
      const basisPoints = 10000 * ((1 + .03642 / 2) ** 2 * fx - (1 + .0504 / 2) ** 2);
      const rounded = Math.round(basisPoints * 10) / 10;
      output.textContent = (rounded > 0 ? "+" : rounded < 0 ? "−" : "") + Math.abs(rounded).toFixed(1) + " bp";
      quote.textContent = "−" + Math.abs(points).toFixed(2) + " won";
      field.setAttribute("aria-valuetext", quote.textContent);
      for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.ryPrice === field.value));
    }
    for (const button of buttons) button.addEventListener("click", () => {
      field.value = button.dataset.ryPrice;
      display();
    });
    field.addEventListener("input", display);
    display();
    control.hidden = false;
  }
  const samples = document.querySelector(".ry-options");
  if (samples) {
    // Display order only. Neither selection changes the subscription or its provider.
    const focus = new URLSearchParams(location.search).get("read");
    if (focus === "stories") samples.prepend(samples.querySelector('[data-ry-kind="stories"]'));
  }
})();

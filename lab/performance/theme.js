/* Apply the stored preference before painting the report. */
(() => {
  "use strict";
  const key = "performance-atlas.appearance";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const choices = ["auto", "light", "dark"];
  let mode = "auto";
  try {
    const saved = localStorage.getItem(key);
    if (choices.includes(saved)) mode = saved;
  } catch {
    // Some browsers disable local file storage. The control still works in this tab.
  }
  function apply() {
    const theme = mode === "auto" ? (system.matches ? "dark" : "light") : mode;
    document.documentElement.dataset.theme = theme;
    const chrome = document.querySelector('meta[name="theme-color"]');
    if (chrome) chrome.content = theme === "dark" ? "#101d30" : "#18263c";
    const menu = document.getElementById("report-theme");
    if (menu) menu.value = mode;
    window.dispatchEvent(
      new CustomEvent("atlas-themechange", { detail: { mode, theme } }),
    );
  }
  apply();
  system.addEventListener("change", () => {
    if (mode === "auto") apply();
  });
  window.addEventListener("storage", (event) => {
    if (event.key !== key && event.key !== null) return;
    mode = choices.includes(event.newValue) ? event.newValue : "auto";
    apply();
  });
  document.addEventListener("DOMContentLoaded", () => {
    const nav = document.getElementById("navigation");
    const masthead = document.querySelector(".topbar");
    const sidebar = document.getElementById("sidebar");
    const scrim = document.getElementById("scrim");
    if (nav && masthead && sidebar && scrim) {
      // Keep the same route buttons. The open phone drawer lives outside the inert frame.
      const compact = window.matchMedia("(max-width: 760px)");
      function placeNavigation() {
        if (compact.matches) scrim.before(sidebar);
        else masthead.after(sidebar);
      }
      compact.addEventListener("change", placeNavigation);
      placeNavigation();

      // Keep URL changes and keyboard navigation visible in the scrollable band.
      function revealRoute() {
        const active = nav.querySelector('[aria-current="page"]');
        if (!active || nav.scrollWidth <= nav.clientWidth) return;
        const item = active.getBoundingClientRect();
        const band = nav.getBoundingClientRect();
        if (item.left < band.left) nav.scrollLeft += item.left - band.left - 4;
        else if (item.right > band.right) nav.scrollLeft += item.right - band.right + 4;
      }
      new MutationObserver(revealRoute).observe(nav, {
        attributes: true, attributeFilter: ["aria-current", "hidden"], subtree: true,
      });
      new ResizeObserver(revealRoute).observe(nav);
      revealRoute();
    }
    const menu = document.getElementById("report-theme");
    menu.value = mode;
    menu.addEventListener("change", () => {
      mode = choices.includes(menu.value) ? menu.value : "auto";
      try {
        localStorage.setItem(key, mode);
      } catch {
        /* Keep the in-tab choice. */
      }
      apply();
    });
  });
})();

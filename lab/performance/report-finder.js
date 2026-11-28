/* Search the active report locally, including sections built from customer data. */
"use strict";
window.AtlasReportFinder = function ({all, views, state, byId, navigate, changeSeries}) {
  const trigger = document.getElementById("report-find");
  const dialog = document.getElementById("report-finder");
  const search = dialog.querySelector("input");
  const list = dialog.querySelector(".find-results");
  const status = dialog.querySelector("[role=status]");
  const pageWords = {
    overview: "equity performance capital sizing budget contracts return CAGR limits portfolio selection decision family group concentration",
    calendar: "monthly heatmap yearly annual growth seasonality",
    drawdowns: "loss peak trough recovery underwater episodes",
    rolling: "window Sharpe Sortino Calmar volatility",
    trades: "win rate expectancy closed profit loss ledger slippage costs",
    activity: "margin collateral exposure active contracts intraday",
    compare: "benchmark correlations construction weights attribution strategies",
    explorer: "histogram distribution observations metrics diagnostics",
    evidence: "assumptions sources methodology verification research"
  };
  let opener;
  function openHeading(heading) {
    for (let el = heading.parentElement; el; el = el.parentElement) {
      if (el.tagName === "DETAILS") el.open = true;
    }
    heading.tabIndex = -1;
    heading.focus({preventScroll:true});
    heading.scrollIntoView({block:"start"});
  }
  function populate() {
    const words = search.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    const portfolio = byId.get(state.id).kind === "portfolio";
    const routes = Object.entries(views).filter(([id]) => id !== "activity" || portfolio).map(([id, [name]]) =>
      ({name, group:"Report pages", words:pageWords[id], go:() => navigate(id)}));
    const headings = [...document.querySelectorAll("#view h2")].map(el =>
      ({name:el.textContent.trim(), group:"On this page", go:() => openHeading(el)}));
    const series = all.filter(s => s.kind !== "benchmark" || all.every(item => item.kind === "benchmark")).map(s =>
      ({name:s.name, group:"Report histories", words:s.kind, go:() => { changeSeries(s.id); navigate("overview"); }}));
    const rows = (words.length ? [...headings, ...routes, ...series] : routes).filter(row =>
      words.every(w => (row.name + " " + (row.words || "")).toLocaleLowerCase().includes(w)));
    const nodes = [];
    let previous;
    for (const row of rows) {
      if (row.group !== previous) {
        const heading = document.createElement("h3");
        heading.textContent = previous = row.group;
        nodes.push(heading);
      }
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = row.name;
      button.addEventListener("click", () => {dialog.close(); row.go();});
      nodes.push(button);
    }
    list.replaceChildren(...nodes);
    list.scrollTop = 0;
    status.textContent = rows.length ? rows.length + (rows.length === 1 ? " match" : " matches") :
      "No matches. Try a report page, chart title, or strategy name.";
  }
  function open() {
    if (document.querySelector("dialog[open]")) return;
    opener = document.activeElement;
    search.value = "";
    populate();
    dialog.showModal();
    search.focus();
  }
  trigger.addEventListener("click", open);
  dialog.querySelector(".find-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    if (document.activeElement === document.body) (opener?.isConnected ? opener : trigger).focus();
  });
  search.addEventListener("input", populate);
  dialog.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      e.preventDefault();
      dialog.close();
      return;
    }
    const matches = [...list.querySelectorAll("button")];
    if (!matches.length) return;
    const i = matches.indexOf(document.activeElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      matches[(i < 0 ? (e.key === "ArrowDown" ? 0 : matches.length - 1) :
        (i + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length)].focus();
    } else if (e.key === "Enter" && document.activeElement === search) {
      e.preventDefault();
      matches[0].click();
    }
  });
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (dialog.open) dialog.close(); else open();
    }
  });
};

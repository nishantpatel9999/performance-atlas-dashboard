(() => {
  "use strict";
  const labels = {failed:"Failed", verified:"Verified", unverified:"Unverified"};
  const percent = new Intl.NumberFormat("en-US", {style:"percent",maximumFractionDigits:4});
  const money = new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",maximumFractionDigits:2,minimumFractionDigits:0});
  const dates = new Intl.DateTimeFormat("en-GB",{day:"2-digit",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit",timeZone:"UTC"});
  function render(series, escape) {
    const policy = series.evidence.historicalPolicy;
    const checks = [["drawdown","Portfolio drawdown",percent],["margin","Required margin / equity",percent],["deposits","Gross external deposits",money]];
    const rows = checks.map(([key,label,format]) => {
      const row = policy[key];
      const known = Number.isFinite(row.value);
      const value = known ? format.format(row.value) : "Unavailable";
      const date = t => typeof t === "number" ? dates.format(t) + " UTC" : t;
      const notes = [row.reason];
      if (row.peakTime != null) notes.push("Peak " + date(row.peakTime));
      if (row.time != null) notes.push("Observed " + date(row.time));
      const ratio = known && row.limit > 0 ? Math.max(0,row.value / row.limit) : null;
      const track = ratio === null ? "" : '<div class="limit-track" aria-hidden="true"><i style="width:' +
        Math.min(100,ratio * 100) + '%"></i></div>';
      return '<div class="limit-cell" data-state="' + row.status + '"><dt>' + label + '</dt><dd><strong>' +
        escape(value) + '</strong><span> of ' + escape(format.format(row.limit)) + ' limit</span></dd>' + track +
        '<details><summary>' + labels[row.status] + '</summary><p>' + escape(notes.filter(Boolean).join(" · ")) + '</p></details></div>';
    }).join("");
    return '<section class="portfolio-policy" data-portfolio-policy aria-label="Historical portfolio policy"><header><div>' +
      '<h2>Portfolio limits</h2><p>Full history' + (policy.baseline ? ' · Modeled baseline' : '') + '</p></div>' +
      '<strong class="limit-status" data-state="' + policy.status + '">' + labels[policy.status] + '</strong></header><dl>' + rows + '</dl></section>';
  }
  window.PortfolioPolicy = {render};
})();

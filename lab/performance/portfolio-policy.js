(() => {
  "use strict";
  const labels = {failed: "Failed", unverified: "Unverified", verified: "Verified"};
  const percent = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 4});
  const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 2});
  function render(series, escape) {
    const policy = series.evidence.historicalPolicy;
    const rows = [["drawdown", "Portfolio drawdown", percent], ["margin", "Required margin / equity", percent],
      ["deposits", "Gross external deposits", usd]].map(([key, label, format]) => {
      const row = policy[key];
      const value = row.value === null ? "Unavailable" : format.format(row.value);
      const when = stamp => typeof stamp === "number" ? new Date(stamp).toISOString() : stamp;
      const dates = [row.peakTime != null && "Peak " + when(row.peakTime), row.time != null && "Observed " + when(row.time)].filter(Boolean);
      return '<div><dt>' + label + ' · ' + escape(format.format(row.limit)) + ' limit</dt><dd><strong>' +
        escape(value) + '</strong> · ' + labels[row.status] + '</dd><small>' +
        escape([row.reason, ...dates].join(" ")) + '</small></div>';
    });
    return '<section class="portfolio-policy" data-portfolio-policy aria-label="Historical portfolio policy"><h2>Historical portfolio policy · ' +
      labels[policy.status] + '</h2><p>Full history' + (policy.baseline ? ' · Modeled baseline' : '') +
      '</p><dl>' + rows.join("") + '</dl></section>';
  }
  window.PortfolioPolicy = {render};
})();

// Present source findings in their original scope. Full inputs stay in the series download.
window.AtlasSourceFindings = function ({escape, decimal, pct, count, niceKey, panel, statList}) {
  const text = value => typeof value === "string" ? value.trim() : "";
  const record = value => value && typeof value === "object" && !Array.isArray(value);
  const list = value => Array.isArray(value) ? value : [];
  const day = value => /^\d{4}-\d\d-\d\d$/.test(text(value)) ? value : "";
  const paragraph = value => value ? '<p class="evidence-text">' + escape(value) + '</p>' : "";
  const disclosure = (title, body) => body ? '<details><summary>' + escape(title) + '</summary>' + body + '</details>' : "";
  const downloadButton = '<button type="button" class="small-button" data-source-download>Download full source records (JSON)</button>';

  function download(series) {
    const blob = new Blob([JSON.stringify(series)], {type: "application/json"});
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.download = (series.id.replace(/[^a-z0-9_-]/gi, "-") || "series") + "-source-records.json";
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  // Only scalar fields belong in a definition list. Nested data, including long
  // contribution histories, remains lossless in the download.
  function fields(obj) {
    if (!record(obj)) return "";
    const rows = Object.entries(obj).filter(([, v]) =>
      text(v) || Number.isFinite(v) || typeof v === "boolean");
    if (!rows.length) return "";
    return '<dl class="metric-list source-records">' + rows.map(([k, v]) =>
      '<div><dt>' + escape(niceKey(k)) + '</dt><dd class="source-value">' + escape(v) + '</dd></div>'
    ).join("") + '</dl>';
  }

  function riskPanels(s) {
    const e = s.evidence || {}, c = e.concentration || {}, sizing = e.portfolioSizing || {};
    const sectors = list(c.sector_shares).filter(v => text(v?.sector) &&
      Number.isFinite(v.share_of_peak_margin) && v.share_of_peak_margin >= 0 && v.share_of_peak_margin <= 1)
      .sort((a, b) => b.share_of_peak_margin - a.share_of_peak_margin);
    const sections = [];
    if (sectors.length) {
      const when = day(c.peak_margin_date);
      const schedule = day(sizing.margin_source_date);
      const unit = text(c.currency) || text(s.currency);
      const bars = values => '<ol class="sector-bars">' + values.map(v => {
        const share = v.share_of_peak_margin * 100;
        const instruments = list(c.instrument_contributors_at_peak)
          .filter(row => row?.sector === v.sector && text(row.instrument)).map(row => row.instrument);
        const codes = instruments.length ? ' <small>' + escape(instruments.join(", ")) + '</small>' : "";
        const amount = Number.isFinite(v.margin_at_peak) && unit && unit !== "INDEX"
          ? decimal(v.margin_at_peak) + " " + unit : "";
        return '<li><div class="sector-label"><strong>' + escape(v.sector) + codes + '</strong><span>' +
          escape(amount) + '</span><b>' + pct(v.share_of_peak_margin) + '</b></div>' +
          '<div class="sector-meter" role="meter" aria-label="' + escape(v.sector + " share of peak margin") +
          '" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + share + '" aria-valuetext="' +
          escape(pct(v.share_of_peak_margin) + " of peak margin") + '"><i style="width:' + share + '%"></i></div></li>';
      }).join("") + "</ol>";
      const title = sectors[0].share_of_peak_margin > 0.5
        ? sectors[0].sector + " accounted for more than half of peak margin."
        : sectors[0].sector + " had the largest share of peak margin.";
      sections.push(panel("Where collateral was concentrated", "Peak overnight margin" + (when ? " · " + when : " · date unspecified"),
        '<p class="evidence-lead">' + escape(title) + '</p>' + bars(sectors.slice(0, 4)) +
        (sectors.length > 4 ? disclosure("Other sectors", bars(sectors.slice(4))) : "") +
        paragraph((schedule ? "Schedule dated " + schedule + ". " : "") +
          "Collateral measures the margin required on that day. Losses can have a different mix."), "", "evidence-risk-panel"));
    }
    const pairs = list(e.memberCorrelations).filter(v => text(v?.left) && text(v.right) &&
      Number.isFinite(v.daily_pnl_correlation) && Math.abs(v.daily_pnl_correlation) <= 1 &&
      Number.isSafeInteger(v.matched_days) && v.matched_days >= 2)
      .sort((a, b) => Math.abs(b.daily_pnl_correlation) - Math.abs(a.daily_pnl_correlation));
    if (pairs.length) {
      const v = pairs[0], r = v.daily_pnl_correlation;
      const names = pair => text(pair.left) + " and " + text(pair.right);
      const displayed = decimal(r, 4);
      const active = Math.abs(r) < 0.05 ? "Near zero" : r > 0 ? "Positive relationship" : "Inverse relationship";
      const endpoints = '<div class="correlation-ends"><span>−1 · Opposite</span><span>0</span><span>+1 · Together</span></div>';
      const more = pairs.length > 1 ? disclosure("Other reported pairs (" + count(pairs.length - 1) + ")",
        statList(pairs.slice(1).map(p => [names(p), decimal(p.daily_pnl_correlation, 4) + " · " + count(p.matched_days) + " matched days"]))) : "";
      sections.push(panel("How members move together", pairs.length > 1 ? "Strongest relationship by magnitude · daily P&L" : "Daily profit and loss · source history",
        '<div class="correlation-reading"><b>' + displayed + '</b><span>' + active + '</span></div>' +
        '<p class="correlation-pair">' + escape(names(v)) + '</p>' +
        '<div class="correlation-axis" aria-hidden="true"><i style="left:' + (r + 1) * 50 + '%"></i></div>' + endpoints +
        paragraph(count(v.matched_days) + " matched days. " + (Math.abs(r) < 0.05 ? "Little linear relationship in this sample. " : "") +
          "Members can still lose together.") + more, "", "evidence-risk-panel"));
    }
    return sections.length ? '<div class="evidence-risk">' + sections.join("") + "</div>" : "";
  }

  function results(container) {
    if (Array.isArray(container)) return container.filter(record);
    return Object.entries(container || {}).flatMap(([family, group]) => {
      const values = group?.results ?? group;
      return (Array.isArray(values) ? values : [values])
        .filter(v => record(v) && (v.family == null || v.family === family)).map(v => ({...v, family}));
    });
  }

  function testDates(r, sizing) {
    const cfg = r.settings || {};
    if (day(cfg.fit_end) && day(cfg.check_end)) return "Selection through " + cfg.fit_end + ". Replay through " + cfg.check_end + ".";
    const start = day(r.start) || day(cfg.start) || day(cfg.window_start) || day(cfg.first);
    const end = day(r.end) || day(cfg.end) || day(cfg.window_end) || day(cfg.last);
    if (start && end) return start + " to " + end + ".";
    if (start) return "Test start " + start + ".";
    if (end) return "Test through " + end + ".";
    const window = list(sizing?.sizing_window);
    if (r.family === "portfolio_sizing" && window.length === 2 && window.every(day))
      return "Sizing window " + window[0] + " to " + window[1] + ". Historical measures use the full replay.";
    return "Test dates unspecified.";
  }

  function testMeasures(r) {
    const m = record(r.metrics) ? {...r, ...r.metrics} : r;
    const values = [];
    const add = (key, label, format) => {
      if (Number.isFinite(m[key])) values.push([label, format(m[key])]);
    };
    const dollars = v => decimal(v) + " USD";
    const percentage = v => decimal(v) + "%";
    if (typeof m.passed === "boolean") values.push(["Source gate", m.passed ? "Passed" : "Failed"]);
    add("net_pnl_usd", "Net profit or loss", dollars);
    add("max_drawdown_percent", "Maximum drawdown", percentage);
    add("max_drawdown_pct", "Maximum drawdown", percentage);
    add("historical_drawdown_pct", "Historical drawdown", percentage);
    add("portfolio_drawdown_usd", "Portfolio drawdown", dollars);
    if (Number.isFinite(m.settings?.account_usd)) add("pool_requirement", "Required pool", dollars);
    add("margin_utilization", "Margin utilization", v => pct(v, 2));
    add("net_sharpe", "Net Sharpe ratio", v => decimal(v, 3));
    add("net_t", "Net t-statistic", v => decimal(v, 2));
    add("session_marks", "Session marks", count);
    if (Number.isSafeInteger(m.feasible) && Number.isSafeInteger(m.combinations_tested))
      values.push(["Feasible combinations", count(m.feasible) + " of " + count(m.combinations_tested)]);
    add("cost_multiplier", "Break-even cost multiple", v => decimal(v) + "×");
    add("retained_net_usd", "Net P&L after removal", dollars);
    add("sharpe", "Sharpe ratio", decimal);
    add("max_drawdown", "Maximum drawdown", v => pct(v, 2));
    const percentiles = list(r.settings?.percentiles);
    for (const [key, label, format] of [
      ["annualized_additive_net_return", "Annualized additive net return", v => pct(v, 2)],
      ["maximum_additive_drawdown", "Maximum additive drawdown", v => pct(v, 2)],
      ["net_sharpe", "Net Sharpe ratio", v => decimal(v)],
    ]) {
      const distribution = m[key];
      if (percentiles.length && percentiles.length <= 5 && percentiles.every(Number.isFinite) &&
          Array.isArray(distribution) && distribution.length === percentiles.length && distribution.every(Number.isFinite)) {
        values.push([label + " (percentiles " + percentiles.join(", ") + ")", distribution.map(format).join(" / ")]);
      }
    }
    return values.length ? '<dl class="test-values">' + values.map(([label, value]) =>
      '<div><dt>' + escape(label) + '</dt><dd>' + escape(value) + '</dd></div>').join("") + '</dl>' : fields(r.metrics);
  }

  function testPanel(e) {
    const incomplete = new Set(["not_run", "not_available", "unavailable", "not_applicable", "skipped", "blocked", "pending", "running", "planned"]);
    const completed = r => text(r.status) && !incomplete.has(r.status.toLowerCase().replace(/[ -]/g, "_"));
    const render = (r, prior) => {
      const title = text(r.label) || text(r.name) || niceKey(text(r.family) || "Research test");
      const notes = text(r.explanation) || text(r.finding) || text(r.reason);
      const extra = Object.fromEntries(Object.entries(r).filter(([k]) => !["family","label","status","name","reason","explanation","finding"].includes(k)));
      return '<article class="evidence-finding"><h3>' + escape(title) + '</h3>' +
        paragraph((prior ? "Earlier source review. " : "") + testDates(r, e.portfolioSizing)) +
        testMeasures(r) + paragraph(notes) +
        disclosure("Analyst details · " + title, fields({status:r.status, ...extra}) + fields(r.settings) + fields(r.metrics)) + '</article>';
    };
    const records = results(e.results).filter(completed);
    // Lead with checks on a later sample when the source identifies both cutoffs.
    const laterCheck = r => Boolean(day(r.settings?.fit_end) && day(r.settings?.check_end));
    const cards = records.sort((a,b) => Number(laterCheck(b)) - Number(laterCheck(a))).map(r => render(r, false));
    if (!cards.length) cards.push(...results(e.originalReview?.results).filter(completed).map(r => render(r, true)));
    return cards.length ? panel("What the tests found", "Each test uses the dates shown. A historical replay can differ from future trading.",
      '<div class="test-findings">' + cards.join("") + "</div>", "", "standalone evidence-tests") : "";
  }

  return {download, downloadButton, fields, riskPanels, testPanel, disclosure, paragraph};
};

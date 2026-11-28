/* Selected-series Overview statistics. Preserve native monetary units. */
(() => {
  "use strict";
  const basisNames = {
    broker_requirement: "Broker requirement",
    required_equity: "Required equity",
    schedule_estimate: "Dated schedule estimate",
    schedule_scenario: "Schedule scenario",
  };
  const day = time => new Date(time).toISOString().slice(0, 10);
  const month = time => day(time).slice(0, 7);
  const inside = (t, range) => t >= range.start && t <= range.end;
  const finite = Number.isFinite;

  function marginPeak(series, range) {
    const spec = series.marginUtilization;
    const marks = new Map();
    const sessionCloses = new Map();
    const buckets = new Map();
    let missing = 0;
    let source, sampling, unit;
    function observe(time, margin, basis, intraday = false) {
      const equity = marks.get(time);
      const ratio = margin / equity;
      if (!(basis in basisNames) || !finite(margin) || margin < 0 || !(equity > 0) || !finite(ratio)) {
        missing++;
        return;
      }
      const bucket = buckets.get(basis) || {matched: 0, intraday: 0, history: []};
      bucket.history.push({time, margin, equity, ratio});
      bucket.matched++;
      if (intraday) bucket.intraday++;
      if (!bucket.peak || ratio > bucket.peak.ratio)
        bucket.peak = {ratio, time, margin, equity};
      buckets.set(basis, bucket);
    }

    if (spec) {
      const find = name => series.diagnostics.find(d => d.name === name);
      const margin = find(spec.marginDiagnostic);
      const equity = spec.equityDiagnostic ? find(spec.equityDiagnostic) : {times: series.times, values: series.equity};
      unit = margin.unit;
      sampling = spec.sampling;
      source = [margin.name, margin.description, spec.equityDiagnostic || "Native account equity", equity.description].filter(Boolean).join(" · ");
      for (let i = 0; i < equity.times.length; i++)
        if (inside(equity.times[i], range)) marks.set(equity.times[i], equity.values[i]);
      for (let i = 0; i < margin.times.length; i++)
        if (inside(margin.times[i], range)) observe(margin.times[i], margin.values[i], spec.basis);
    } else if (series.activity && series.currency === "USD") {
      unit = "USD";
      source = series.activity.source;
      // Date-only activity explicitly describes the session close. A daily UTC
      // series can supply that close. Never substitute a close for an intraday mark.
      const byDay = series.frequency === "daily" && (series.activity.timeZone || "UTC") === "UTC";
      for (let i = 0; i < series.times.length; i++) {
        const t = series.times[i];
        if (inside(t, range)) marks.set(t, series.equity[i]);
        if (byDay) sessionCloses.set(day(t), t);
      }
      for (const row of series.activity.rows) {
        const close = row.closeTime ?? sessionCloses.get(row.date);
        if (close != null && inside(close, range)) {
          observe(close, row.marginUsd, row.marginBasis);
        } else if (close == null && row.date >= day(range.start) && row.date <= day(range.end)) missing++;
        for (const point of row.intradayMargin || []) {
          if (!inside(point.time, range)) continue;
          if (point.time === close && point.marginBasis === row.marginBasis && point.marginUsd === row.marginUsd) continue;
          observe(point.time, point.marginUsd, point.marginBasis, true);
        }
      }
    }
    // Keep measurements on one basis. A lower-priority scenario can have a larger peak.
    const basis = Object.keys(basisNames).find(key => buckets.has(key));
    const best = buckets.get(basis);
    const other = [...buckets.values()].reduce((n, b) => n + (b === best ? 0 : b.matched), 0);
    return {peak: best?.peak, history: best?.history || [], matched: best?.matched || 0, missing, other, unit, source,
      basis: basisNames[basis || spec?.basis], sampling: sampling || (best?.intraday ? "Matched intraday and closing marks" : "Session closes")};
  }

  function tradeMetrics(series, analysis, range) {
    const ledger = series.trades;
    const selected = (ledger || []).filter(row => inside(row.time, range));
    const summary = series.tradeSummary || {};
    const totals = [summary.closedTrades, summary.count].filter(Number.isSafeInteger);
    const evidence = series.evidence || {};
    const flags = [evidence.tradeCoverage, evidence.sourceHorizon?.tradeCoverage].filter(Boolean);
    const partial = flags.some(v => /partial|incomplete/i.test(v));
    const conflict = totals.some(n => n !== ledger?.length);
    const complete = Array.isArray(ledger) && !partial && !conflict &&
      (totals.length > 0 || flags.some(v => /^complete(?:$| for )/i.test(v)));
    const scope = !Array.isArray(ledger) ? "Dated trades unavailable" : partial ? "Partial dated ledger" :
      conflict ? "Source and dated counts differ" : !complete ? "Ledger completeness unconfirmed" : "Complete dated ledger";
    const months = new Map(analysis.months.filter(p => p.coverage === "full" && series.frequency !== "annual")
      .map(p => [p.year + "-" + String(p.month).padStart(2, "0"), 0]));
    let wins = 0, flat = 0, valid = 0, mean = 0, direct = 0;
    for (const row of selected) {
      if (row.pnl > 0) wins++;
      if (row.pnl === 0) flat++;
      const key = month(row.time);
      if (months.has(key)) months.set(key, months.get(key) + 1);
      const explicit = finite(row.netReturnFraction);
      const value = explicit ? row.netReturnFraction : row.capitalBase > 0 ? row.pnl / row.capitalBase : null;
      if (finite(value) && series.tradeReturnBasis) {
        valid++;
        if (explicit) direct++;
        mean = mean * ((valid - 1) / valid) + value / valid;
      }
    }
    const closes = [...months.values()].reduce((sum, n) => sum + n, 0);
    const n = selected.length;
    return {n, wins, flat, losses: n - wins - flat, valid, direct, complete, scope, months, closes,
      winRate: complete && n ? wins / n : null,
      expectancy: complete && n && valid === n && finite(mean) ? mean : null,
      frequency: complete && months.size ? closes / months.size : null};
  }

  function render(series, analysis, range, {escape, pct, decimal, count, panel, statList, linkView, marginCharts}) {
    if (series.kind === "benchmark") return "";
    const margin = marginPeak(series, range);
    const trade = tradeMetrics(series, analysis, range);
    const years = analysis.years.filter(p => p.coverage === "full" && finite(p.return));
    let marks = 0, depth = 0;
    for (const value of analysis.drawdown)
      if (finite(value)) depth += (value - depth) / ++marks;
    const card = (id, label, value, note, definition, rows, view, action) =>
      '<details class="overview-stat" data-overview-stat="' + id + '"><summary><span>' + escape(label) +
      '</span><strong>' + escape(value) + '</strong><small>' + escape(note) + '</small></summary><div class="overview-stat-body"><p>' +
      escape(definition) + '</p>' + statList(rows) + linkView(view, action) + '</div></details>';
    const peak = margin.peak;
    const percent = v => finite(v) ? pct(v, 2) : "Unavailable";
    const num = v => finite(v) ? decimal(v, 2) : "Unavailable";
    const periodNote = count(trade.months.size) + " complete months";
    const cash = v => decimal(v, 2) + " " + margin.unit;
    const marginRows = [
      ["Sampling", margin.sampling], ["Margin basis", margin.basis || "Unavailable"],
      ["Matched observations", count(margin.matched)], ["Missing or unmatched observations", count(margin.missing)],
    ];
    if (margin.other) marginRows.push(["Observations on other bases", count(margin.other)]);
    if (peak) marginRows.push(["Peak time (UTC)", new Date(peak.time).toISOString()], ["Margin at peak", cash(peak.margin)], ["Equity at peak", cash(peak.equity)]);
    if (margin.source) marginRows.push(["Source", margin.source]);
    const exclusions = analysis.years.length - years.length;
    const zeroMonths = [...trade.months.values()].filter(n => n === 0).length;
    const matchNote = count(trade.valid) + " of " + count(trade.n) + " closes with returns";
    const cards = [
      card("margin", "Peak margin utilization", percent(peak?.ratio),
        peak ? margin.basis + " · " + margin.sampling + (margin.missing ? " · partial marks" : "") : "Matched account marks unavailable",
        "Highest observed required margin divided by positive account equity at the same mark. Broker requirements take priority over estimates and scenarios.",
        marginRows, series.kind === "portfolio" && series.activity ? "activity" : "explorer", "Explore margin sources"),
      card("frequency", "Average closed trades per month", num(trade.frequency), trade.complete ? periodNote : trade.scope,
        "Total exits in complete calendar months divided by the number of those months. Each covered month with zero exits counts.",
        [["Ledger", trade.scope], ["Complete months", count(trade.months.size)], ["Dated closes in those months", count(trade.closes)],
         ["Months with zero dated closes", count(zeroMonths)], ["Other dated closes", count(trade.n - trade.closes)]], "trades", "Explore closed trades"),
      card("drawdown", "Average sampled drawdown", percent(marks ? depth : null), count(marks) + " observed equity marks",
        "Arithmetic mean of the signed percentage below the running high at each selected equity mark. A high counts as zero. The selection uses its opening equity as the initial high.",
        [["Observed marks", count(marks)], ["Worst sampled drawdown", percent(analysis.summary.maxDrawdown)], ["Detected return gaps", count(analysis.meta.gaps.length)]], "drawdowns", "Explore drawdowns"),
      card("annual", "Average annual growth", percent(analysis.summary.meanYearReturn), "Arithmetic mean · " + count(years.length) + " full years",
        "Each complete calendar year has equal weight, including a zero-return year. CAGR compounds the opening and closing equity over elapsed time.",
        [["Full calendar years", count(years.length)], ["Partial or gapped year records", count(exclusions)], ["Selected-period CAGR", percent(analysis.summary.cagr)],
         ...years.map(y => [String(y.year), percent(y.return)])], "calendar", "Explore calendar returns"),
      card("win", "Closed-trade win rate", percent(trade.winRate), trade.complete ? count(trade.n) + " closed trades" : trade.scope,
        "Winning net closed trades divided by all closed trades in the selected dates. Losses and flat outcomes both count in the denominator.",
        [["Ledger", trade.scope], ["Observed wins", count(trade.wins)], ["Observed losses", count(trade.losses)], ["Observed flats", count(trade.flat)]], "trades", "Explore outcomes"),
      card("expectancy", "Trade expectancy (%)", percent(trade.expectancy), trade.complete ? matchNote : trade.scope,
        "Arithmetic mean of net percentage returns per closed trade. Each exit has equal weight. Every selected trade needs a return on its documented positive capital base.",
        [["Ledger", trade.scope], ["Return coverage", matchNote], ["Supplied net returns", count(trade.direct)], ["Returns from net P&L and capital", count(trade.valid - trade.direct)],
         ["Denominator basis", series.tradeReturnBasis || "Unavailable"]], "trades", "Explore trade outcomes"),
    ];
    return panel("Trading and risk measures", "Select a measure to see its calculation and source coverage.",
      '<div class="overview-stat-grid">' + cards.join("") + "</div>", "", "standalone") + (marginCharts && margin.history.length ? marginCharts(margin, series) : "");
  }
  const api = {render, marginPeak, tradeMetrics};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.OverviewStats = api;
})();

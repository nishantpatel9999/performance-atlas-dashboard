/* Overview of a single portfolio's dated capital and contract evidence. */
(function (root) {
  "use strict";
  const known = Number.isFinite;
  const field = value => known(value) ? value : null;
  const own = (obj, key) => Object.prototype.hasOwnProperty.call(obj || {}, key);
  function snapshotAt(data, to) {
    const snapshots = data.snapshots || [];
    let lo = 0, hi = snapshots.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (snapshots[mid].date <= to) lo = mid + 1;
      else hi = mid;
    }
    return snapshots[lo - 1];
  }
  function total(members, key) {
    if (!Array.isArray(members) || members.some(m => !known(m[key]))) return null;
    return members.reduce((sum, m) => sum + m[key], 0);
  }
  function observe(stat, value, point) {
    stat.count++;
    stat.last = field(value);
    stat.lastPoint = point;
    if (!known(value)) return;
    stat.known++;
    if (stat.peak === null || value > stat.peak) {
      stat.peak = value;
      stat.peakPoint = point;
    }
  }
  const empty = () => ({count:0, known:0, last:null, peak:null, lastPoint:null, peakPoint:null});
  // Use source-assigned session dates. A simultaneous portfolio peak cannot be
  // reconstructed by adding the peaks of different strategies.
  function summarize(data, from, to, strategyId = null) {
    const snapshot = snapshotAt(data, to);
    const members = snapshot?.members;
    const map = new Map((members || []).map(m => [m.strategyId, m]));
    const activity = new Map();
    const stat = empty();
    for (const point of data.observations || []) {
      if (point.date < from || point.date > to) continue;
      observe(stat, strategyId === null ? point.grossContracts :
        own(point.byStrategy, strategyId) ? point.byStrategy[strategyId] : null, point);
      for (const [id, value] of Object.entries(point.byStrategy || {})) {
        if (!activity.has(id)) activity.set(id, empty());
        observe(activity.get(id), value, point);
      }
    }
    const ids = strategyId === null ? new Set([...map.keys(), ...activity.keys()]) : [strategyId];
    const rows = Array.from(ids, id => {
      const m = map.get(id), record = activity.get(id);
      return {id, budget:field(m?.sizingBudget), configured:field(m?.configuredContracts),
        open:record && record.lastPoint === stat.lastPoint ? record.last : null,
        peak:record?.peak ?? null, peakPoint:record?.peakPoint};
    });
    const focus = map.get(strategyId);
    return {snapshot, rows, stat, starting:data.fundingDate <= to ? field(data.startingFunding) : null,
      budget:strategyId === null ? total(members, "sizingBudget") : field(focus?.sizingBudget),
      configured:strategyId === null ? total(members, "configuredContracts") : field(focus?.configuredContracts)};
  }
  const html = s => String(s ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
  const fmt = n => known(n) ? n.toLocaleString("en-US", {maximumFractionDigits:8}) : "—";
  const symbols = {USD:"$", EUR:"€", GBP:"£"};
  function money(n, currency) {
    if (!known(n)) return "—";
    const number = n.toLocaleString("en-US",{maximumFractionDigits:2});
    return own(symbols,currency) ? symbols[currency] + number : number + " " + html(currency);
  }
  function stamp(p) {
    if (!p) return "";
    return new Date(p.time).toISOString().replace("T", " ").slice(0,19) + " UTC";
  }
  function tile(label, value, help) {
    return '<div class="alloc-tile"><dt>' + label + '</dt><dd>' + value + '</dd><small>' + html(help) + '</small></div>';
  }
  function candidates(all, series, to) {
    if (series.kind === "portfolio") return [series];
    return all.filter(p => p.kind === "portfolio" && (
      p.holdings?.some(m => m.id === series.id) ||
      p.allocation?.snapshots?.some(s => s.date <= to && s.members?.some(m => m.strategyId === series.id)) ||
      p.allocation?.observations?.some(r => r.date <= to && own(r.byStrategy,series.id))));
  }
  function render({all, series, preferred, from, to, panel, jump, marks}) {
    if (series.kind === "benchmark") return "";
    const options = candidates(all, series, to);
    const portfolio = options.find(p => p.id === preferred) || options[0];
    const strategy = series.kind === "strategy";
    const select = options.length > 1 ? '<label class="alloc-select">Portfolio <select class="input-select" id="allocation-context">' +
      options.map(p => '<option value="' + html(p.id) + '"' + (p === portfolio ? ' selected' : '') + '>' + html(p.name) + '</option>').join("") +
      '</select></label>' : "";
    const collateral = portfolio ? '<button type="button" class="small-button" data-allocation-activity="' +
      html(portfolio.id) + '">Activity and margin →</button>' : "";
    const charts = '<button type="button" class="small-button" data-allocation-charts>Equity curve ↑</button>';
    const data = portfolio?.allocation;
    if (!data || data.version !== 1) {
      const equity = marks ? '<dl class="equity-marks">' +
        tile("Opening equity", money(marks.opening,series.currency), marks.from) +
        tile("Closing equity", money(marks.closing,series.currency), marks.to) + '</dl>' : "";
      return panel("Capital and contracts", series.name + (series.currency ? " · " + series.currency : ""),
        equity + '<p class="alloc-note">The source supplied no dated allocation ledger for this selection. See Evidence and methods for the sizing records.</p>',
        select + charts + (collateral || jump("evidence","View evidence")), "alloc-panel");
    }
    const {rows, stat, snapshot, starting, budget, configured} = summarize(data,from,to,strategy ? series.id : null);
    const date = snapshot ? "Snapshot " + snapshot.date : "No dated snapshot";
    const pool = {pooled:"Shared cash pool", separate:"Separate accounts", unknown:"Funding model unspecified"}[data.cashModel] || "Funding model unspecified";
    const cash = n => money(n,data.currency);
    const fundingHelp = data.cashModel === "pooled" ? "Sizing budgets can reuse the same pool of cash." :
      "Sizing budgets set position sizes. Deposits measure cash paid into the account.";
    const nameMap = new Map(all.map(s => [s.id,s]));
    const group = (heading, tiles) => '<section class="alloc-group"><h3>' + heading + '</h3><dl class="alloc-tiles">' + tiles + '</dl></section>';
    const funding = strategy ? "" : group("Account funding",
      tile("Starting funding",cash(starting),known(starting) ? data.fundingDate : "Opening amount") +
      tile("Cumulative deposits",cash(snapshot?.cumulativeDeposits),"Includes starting funding") +
      tile("Account equity",cash(snapshot?.accountEquity),"Marked account value")
    );
    const positions = group("Strategy sizing and positions", tile(strategy ? "Strategy sizing budget" : "Total sizing budget",cash(budget),
      strategy ? "Position-sizing allowance" : "Sum of strategy allowances") +
      tile("Configured contracts",fmt(configured),"Planned position sizes") +
      tile("Latest open contracts",fmt(stat.last),stamp(stat.lastPoint) || "No observation in range") +
      tile("Peak open contracts",fmt(stat.peak),stamp(stat.peakPoint) || "No quantity recorded"));
    const summary = '<div class="alloc-summary">' + funding + positions + '</div>';
    const largestBudget = rows.reduce((largest, r) => Math.max(largest, r.budget ?? 0), 0);
    const budgetCell = value => {
      const amount = cash(value);
      if (!known(value) || largestBudget <= 0 || rows.length < 2) return amount;
      const share = (100 * (value / largestBudget)).toFixed(2);
      return amount + '<span class="budget-track" aria-hidden="true"><span style="width:' + share + '%"></span></span>';
    };
    const row = r => {
      const member = nameMap.get(r.id);
      const name = html(member?.name || r.id);
      const label = member?.kind === "strategy" ? '<button class="dir-button" type="button" data-series="' + html(r.id) + '">' + name + '</button>' : name;
      return '<tr><th scope="row">' + label + '</th><td>' + budgetCell(r.budget) + '</td><td>' + fmt(r.configured) +
        '</td><td>' + fmt(r.open) + '</td><td title="' + html(stamp(r.peakPoint)) + '">' + fmt(r.peak) + '</td></tr>';
    };
    const ledger = records => '<div class="table-wrap alloc-ledger" tabindex="0" role="region" aria-label="Strategy budgets and contracts"><table>' +
      '<thead><tr><th scope="col">Strategy</th><th scope="col">Sizing budget (' + html(data.currency) + ')</th><th scope="col">Configured contracts</th><th scope="col">Latest open contracts</th><th scope="col">Peak open contracts</th></tr></thead><tbody>' + records.map(row).join("") + '</tbody></table></div>';
    const breakdown = strategy || !rows.length ? "" : ledger(rows.slice(0,4)) +
      (rows.length > 4 ? '<details class="alloc-more"><summary>Show ' + fmt(rows.length - 4) + ' more strategies</summary>' + ledger(rows.slice(4)) + '</details>' : "");
    const basis = {modeled:"Modeled positions", broker:"Broker positions"}[data.observationBasis] || "Reported positions";
    const period = !stat.count
      ? "No position observations were supplied for these dates. Open contract counts are unknown."
      : !stat.known
        ? "Positions were observed, but the source did not supply an open contract count for this selection."
        : basis + ". Open counts use absolute quantities at the same recorded time. " + stat.known + " of " +
      stat.count + " supplied observations have a " + (strategy ? "strategy" : "portfolio") + " count in " + from + " – " + to + ".";
    const coverage = stat.known
      ? '<details class="alloc-more"><summary>Position coverage</summary><p class="alloc-note">' + html(period) + '</p></details>'
      : '<p class="alloc-note">' + html(period) + '</p>';
    const details = '<p class="alloc-note">' + html(fundingHelp) + ' A dash means unavailable.</p>' +
      breakdown + coverage;
    return panel("Capital and contracts", portfolio.name + " · " + pool + " · " + data.currency + " · " + date,
      summary + details, select + charts + collateral, "alloc-panel");
  }
  const api = {summarize, render};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PerformanceAllocation = api;
})(globalThis);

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
  function constructionPanel(plan, all, to, lastHistoryDay, panel) {
    if (!plan || !Array.isArray(plan.members) || !plan.members.length) return "";
    const heading = "How this portfolio was sized";
    if (plan.asOf > to && to !== lastHistoryDay) {
      return panel(heading, "", '<p class="alloc-note">The sizing record was prepared after the selected end date.</p>');
    }
    const names = new Map(all.map(s => [s.id,s.name]));
    const n = plan.members.length;
    const target = 100 / n;
    const assigned = plan.members.reduce((sum, m) => sum + m.budget, 0);
    const pct = x => x.toLocaleString("en-US", {maximumFractionDigits:2});
    const cash = x => money(x, plan.currency);
    const whole = plan.mode === "whole_contract";
    const members = plan.members.map(m => ({
      ...m, name:names.get(m.id) || m.id, weight:assigned ? 100 * (m.budget / assigned) : null
    })).sort((a,b) => Math.abs(b.weight - target) - Math.abs(a.weight - target) || a.name.localeCompare(b.name));
    const first = members[0];
    const spread = assigned ? pct(Math.abs(first.weight - target)) + " percentage points" : "Unavailable";
    const facts = '<dl class="alloc-tiles">' +
      tile("Target per strategy", cash(plan.targetPerMember), pct(target) + "% of the total target across " + n + " strategies") +
      tile("Combined sizing budget", cash(assigned), "Sum of the assigned strategy budgets") +
      tile("Largest gap from target share", spread, assigned ? first.name : "No budget was assigned") + '</dl>';
    const rows = members.map(m => '<tr><th scope="row">' + html(m.name) + '</th><td>' + fmt(m.quantity) +
      '</td><td>' + cash(m.budget) + '</td><td>' + (m.weight === null ? "—" : pct(m.weight) + "%") +
      '</td><td>' + (m.weight === null ? "—" : (m.weight > target ? "+" : "") + pct(m.weight - target) + " pp") + '</td></tr>').join("");
    const quantity = whole ? "Planned contracts" : "Contract equivalents";
    const detail = '<details class="alloc-more"><summary>Compare all ' + n + ' strategy budgets</summary>' +
      '<div class="table-wrap alloc-ledger" tabindex="0" role="region" aria-label="Target and assigned strategy budgets"><table>' +
      '<caption>Each row shows one strategy in the sizing plan on ' + html(plan.asOf) +
      '. Assigned share divides its budget by the combined budget. The gap is the difference from the equal target, in percentage points (pp).</caption>' +
      '<thead><tr><th scope="col">Strategy</th><th scope="col">' + quantity + '</th><th scope="col">Assigned budget (' + html(plan.currency) +
      ')</th><th scope="col">Assigned share</th><th scope="col">Gap from equal share</th></tr></thead><tbody>' + rows + '</tbody></table></div></details>';
    const timing = plan.asOf > to ? '<p class="alloc-note">This retrospective sizing plan was recorded after the performance history ended. It describes the model used to replay that history.</p>' : "";
    const explanation = timing + '<p class="alloc-note">' + html(plan.policy) + '</p>' +
      (plan.reservePolicy ? '<p class="alloc-note">' + html(plan.reservePolicy) + '</p>' : "");
    return panel(heading, (whole ? "Whole contracts" : "Fractional research benchmark") + " · Sizing record " + plan.asOf,
      facts + explanation + detail, "", "alloc-panel");
  }
  const equalityNames = {
    equal_capital:"Equal starting capital per strategy", equal_equity:"Equal deployed equity", capital_step:"Capital required per strategy",
    standalone_sigma:"Standalone dollar volatility", standalone_drawdown:"Standalone dollar drawdown",
    portfolio_volatility_contribution:"Contribution to portfolio volatility",
    portfolio_drawdown_contribution:"Contribution to portfolio drawdown",
  };
  function sizingStudy(study, all, panel) {
    if (!study?.selected || !study.search) return "";
    const selected = study.selected;
    const share = n => known(n) ? (100*n).toLocaleString("en-US",{maximumFractionDigits:2}) + "%" : "—";
    const basis = equalityNames[study.equalityBasis] || study.equalityBasis;
    const count = Object.keys(selected.contracts).length;
    const names = new Map(all.map(s => [s.id, s.name]));
    const target = 1 / count;
    const funded = study.equalityBasis === "equal_capital";
    const records = Object.entries(selected.contracts).map(([id,quantity]) => {
      const achieved = selected.basisShares[id];
      return '<tr><th scope="row">' + html(names.get(id) || id) + '</th><td>' + fmt(quantity) +
        '</td><td>' + share(target) + '</td><td>' + share(achieved) + '</td>' +
        (funded ? '<td>' + money(selected.allowanceByMember[id], 'USD') + '</td><td>' + money(selected.deployedEquityByMember[id], 'USD') + '</td><td>' + money(selected.idleEquityByMember[id], 'USD') + '</td>' : '') + '</tr>';
    }).join("");
    const coverage = fmt(study.search.evaluated) + " of " + fmt(study.search.total) + " permitted contract combinations tested.";
    const scope = study.search.total === 1 ? "Only one permitted contract mix" : study.status === "optimal" ? "Best within the tested limits" : "Best feasible mix found in a limited search";
    const usesEquity = study.objective === "maximize_assigned_equity";
    const objective = usesEquity ? "the largest share of opening equity deployed in whole contracts" : "the highest average margin use";
    const criterion = usesEquity ? tile("Deployed equity", share(selected.equityUtilization), "Objective · share of opening equity") :
      tile("Mean margin utilization", share(selected.meanUtilization), "Objective across calibration settlements");
    const tiles = tile("Equal-weight basis", html(basis), share(target) + " target per strategy") +
      criterion +
      tile("Peak margin utilization", share(selected.peakUtilization), "Limit " + share(study.utilizationCapBps/10000)) +
      tile("Maximum drawdown", share(selected.maxDrawdownFraction), "Limit " + share(study.maxDrawdownBps/10000));
    const risk = study.riskBasis === "portfolio_daily_sigma" ? "Daily volatility of combined net profit and loss" : "Sum of standalone daily dollar volatilities";
    const riskLimit = known(study.maxRiskBps) ? ' Its limit is ' + share(study.maxRiskBps/10000) + '.' : '';
    const equalityLimit = funded ? ' Strategy budgets differ by at most one cent when the pool cannot split evenly.' :
      ' Maximum permitted gap from the equal share: ' + fmt(study.maxWeightDriftBps/100) + ' percentage points.';
    const constraints = '<p class="alloc-note">' + html(risk) + ' was ' + share(selected.riskFraction) +
      ' of opening equity.' + riskLimit + equalityLimit + (known(selected.residualEquityUsd) ?
      ' Undeployed account equity is ' + money(selected.residualEquityUsd,'USD') + ', including the common reserve of ' + money(study.commonReserveUsd,'USD') + '.' : '') + '</p>';
    const baseline = study.baseline ? '<p class="alloc-note">Original-size comparison · Mean margin use ' +
      share(study.baseline.meanUtilization) + ' · peak use ' + share(study.baseline.peakUtilization) +
      ' · maximum drawdown ' + share(study.baseline.maxDrawdownFraction) + ' · ' + html(study.baseline.status) + '.</p>' : '';
    const later = study.holdout;
    const check = later ? '<p class="alloc-note">Later test with sizes fixed · ' + html(later.window.join(" to ")) +
      ' · ' + (later.status === "feasible" ? "Passed the supplied limits" : "Failed a supplied limit") +
      '. Mean utilization ' + share(later.meanUtilization) + ', peak utilization ' + share(later.peakUtilization) +
      ', maximum drawdown ' + share(later.maxDrawdownFraction) + '.' +
      (later.baseline ? ' Original-size comparison on the same later dates: mean utilization ' + share(later.baseline.meanUtilization) + ', maximum drawdown ' + share(later.baseline.maxDrawdownFraction) + '.' : '') + '</p>' :
      '<p class="alloc-note">Tested on the same dates used to select the sizes. A later test has not been supplied.</p>';
    const ledger = '<div class="table-wrap alloc-ledger" tabindex="0" role="region" aria-label="Selected quantities and shares"><table>' +
      '<caption>' + (funded ? 'Each row shows a strategy’s starting allowance, the amount used by its whole contracts, and the cash left in that allowance.' : 'Each row shows one strategy’s planned contracts, target share and measured share under the selected sizing rule.') + '</caption><thead><tr><th scope="col">Strategy</th><th scope="col">Planned contracts</th>' +
      '<th scope="col">Target share</th><th scope="col">Achieved share</th>' +
      (funded ? '<th scope="col">Funded capital</th><th scope="col">Deployed equity</th><th scope="col">Idle cash</th>' : '') +
      '</tr></thead><tbody>' + records + '</tbody></table></div>';
    return panel("Portfolio sizing decision", scope + (study.evidenceKind === "synthetic" ? " · Synthetic example dated " : " · Historical study dated ") + study.asOf,
      '<p class="alloc-note">' + (study.search.total === 1 ? 'The permitted sizes left no alternative combination to compare. ' : 'The search favored ' + objective + ' among combinations that met the declared limits. ') +
      html(coverage) + (funded ? ' Each strategy starts with the same funded allowance, subject to cent rounding. Whole contracts determine how much of its allowance it uses.' : '') + ' The equity and margin charts replay the selected contract counts.</p><dl class="alloc-tiles">' +
      tiles + '</dl>' + constraints + baseline + check + '<details class="alloc-more"><summary>Selected weights and margin sources</summary>' +
      ledger + '<p class="alloc-note">Broker or exchange input · ' + html(study.accountMarginSource || study.marginSource) +
      '<br>Applicable regulatory input · ' + html(study.regulatorySource) + '</p></details>', "", "alloc-panel");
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
    const lastTime = series.times?.at(-1);
    const lastDay = known(lastTime) ? new Date(lastTime).toISOString().slice(0,10) : null;
    const construction = strategy ? "" : constructionPanel(series.evidence?.equalTarget, all, to, lastDay, panel);
    const search = strategy ? "" : sizingStudy(series.evidence?.sizingSearch, all, panel);
    const notice = !strategy && typeof series.evidence?.sizingNotice === "string" ?
      '<p class="alloc-note">' + html(series.evidence.sizingNotice) + '</p>' : "";
    const data = portfolio?.allocation;
    if (!data || data.version !== 1) {
      const equity = marks ? '<dl class="equity-marks">' +
        tile("Opening equity", money(marks.opening,series.currency), marks.from) +
        tile("Closing equity", money(marks.closing,series.currency), marks.to) + '</dl>' : "";
      return panel("Capital and contracts", series.name + (series.currency ? " · " + series.currency : ""),
        notice + equity + '<p class="alloc-note">The source supplied no dated allocation ledger for this selection. See Evidence and methods for the sizing records.</p>',
        select + charts + (collateral || jump("evidence","View evidence")), "alloc-panel") + construction;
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
    const budgetCell = value => {
      const amount = cash(value);
      if (!known(value) || !known(budget) || budget <= 0 || rows.length < 2) return amount;
      const share = (100 * value / budget).toFixed(2);
      return amount + ' <small>(' + share + '%)</small><span class="budget-track" aria-hidden="true"><span style="width:' + share + '%"></span></span>';
    };
    const row = r => {
      const member = nameMap.get(r.id);
      const name = html(member?.name || r.id);
      const label = member?.kind === "strategy" ? '<button class="dir-button" type="button" data-series="' + html(r.id) + '">' + name + '</button>' : name;
      return '<tr><th scope="row">' + label + '</th><td>' + budgetCell(r.budget) + '</td><td>' + fmt(r.configured) +
        '</td><td>' + fmt(r.open) + '</td><td title="' + html(stamp(r.peakPoint)) + '">' + fmt(r.peak) + '</td></tr>';
    };
    const ledger = (records, continued = false) => '<div class="table-wrap alloc-ledger" tabindex="0" role="region" aria-label="Strategy budgets and contracts"><table>' +
      '<caption>' + (continued ? 'Remaining strategies. ' : '') + 'One row per strategy. Budgets and planned contracts use the latest available snapshot. Open and peak quantities use observations from ' + html(from) + ' to ' + html(to) + '.</caption><thead><tr><th scope="col">Strategy</th><th scope="col">Sizing budget (' + html(data.currency) + ')</th><th scope="col">Configured contracts</th><th scope="col">Latest open contracts</th><th scope="col">Peak open contracts</th></tr></thead><tbody>' + records.map(row).join("") + '</tbody></table></div>';
    const breakdown = strategy || !rows.length ? "" : ledger(rows.slice(0,4)) +
      (rows.length > 4 ? '<details class="alloc-more"><summary>Show ' + fmt(rows.length - 4) + ' more strategies</summary>' + ledger(rows.slice(4), true) + '</details>' : "");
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
    return search + panel("Capital and contracts", portfolio.name + " · " + pool + " · " + data.currency + " · " + date,
      notice + summary + details, select + charts + collateral, "alloc-panel") + construction;
  }
  const api = {summarize, render};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PerformanceAllocation = api;
})(globalThis);

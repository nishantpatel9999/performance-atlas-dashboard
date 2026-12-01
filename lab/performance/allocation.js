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
      html(coverage) + ' This search assessed a single sizing objective. Multiobjective selection and family concentration were outside its scope.' + (funded ? ' Each strategy starts with the same funded allowance, subject to cent rounding. Whole contracts determine how much of its allowance it uses.' : '') + ' The equity and margin charts replay the selected contract counts.</p><dl class="alloc-tiles">' +
      tiles + '</dl>' + constraints + baseline + check + '<details class="alloc-more"><summary>Selected weights and margin sources</summary>' +
      ledger + '<p class="alloc-note">Broker or exchange input · ' + html(study.accountMarginSource || study.marginSource) +
      '<br>Applicable regulatory input · ' + html(study.regulatorySource) + '</p></details>', "", "alloc-panel");
  }
  function selectionStudy(study, to, panel) {
    if (!study) return "";
    if (to < study.asOf) {
      return panel("Portfolio selection decision", "Decision dated " + study.asOf,
        '<p class="alloc-note">The decision was recorded after the selected end date.</p>', "", "alloc-panel");
    }
    const share = n => known(n) ? (100 * n).toLocaleString("en-US", {maximumFractionDigits:2}) + "%" : "—";
    const dollars = n => known(n) ? money(n / 100, "USD") : "—";
    const chosen = study.candidates.find(c => c.id === study.selected);
    const control = study.control;
    const dates = values => html(values[0]) + " to " + html(values.at(-1));
    const coverage = study.coverage;
    const scope = coverage.method === "supplied_shortlist" ? fmt(coverage.tested) + (coverage.controlAdded ? " candidates including the control" : " supplied candidates") :
      fmt(coverage.tested) + " of " + fmt(coverage.domainSize) + " permitted combinations";
    const method = {exhaustive:"Exhaustive search", bounded:"Limited search", supplied_shortlist:"Supplied shortlist"};
    const retained = chosen && control.status === "feasible" &&
      Object.keys(chosen.contracts).length === Object.keys(control.contracts).length &&
      Object.entries(chosen.contracts).every(([id, q]) => control.contracts[id] === q);
    const outcome = retained ? "Equal capital retained · " + html(chosen.id) : chosen ? "Selected for research: " + html(chosen.id) :
      study.status === "incomplete" ? "Incomplete assessment. No candidate selected." : "No feasible candidate.";
    const addition = coverage.controlAdded ? " The search included the equal-capital contract mix." : "";
    const intro = '<p class="evidence-lead">' + outcome + '</p><p class="alloc-note">' +
      html(method[coverage.method]) + ' · ' + scope + '. ' + fmt(study.ranking.length) + ' qualified for ranking.' + addition + ' ' +
      'This decision applies to research only. Live trading requires a separate decision.</p>';
    const chronology = '<p class="alloc-note">Preference ranking used ' + dates(study.fitDates) +
      '. The full replay covered ' + dates(study.replayDates) + '. The holdout starts ' + html(study.holdoutStart) + '.</p>';
    const reasons = Array.from(new Set(study.candidates.flatMap(c => c.reasons))).map(reason =>
      html(reason.replace(/[._]/g, " ")));
    const reasonsText = reasons.length ? '<p class="alloc-note">Reported reasons for exclusion or missing evidence · ' +
      reasons.join(", ") + '.</p>' : "";
    const table = (label, columns, rows) => '<div class="table-wrap alloc-ledger" tabindex="0" role="region" aria-label="' +
      html(label) + '"><table><caption>' + html(label) + '</caption><thead><tr>' +
      columns.map(c => '<th scope="col">' + html(c) + '</th>').join("") + '</tr></thead><tbody>' + rows + '</tbody></table></div>';
    const assessed = chosen ? [chosen, control] : [control];
    const labels = assessed.map(c => c === control ? "Equal-capital control" : c.id);
    const measure = (name, read) => '<tr><th scope="row">' + html(name) + '</th>' +
      assessed.map(c => '<td>' + read(c) + '</td>').join("") + '</tr>';
    const growth = study.growthMetric === "cagr" ? "Compound annual growth rate (CAGR)" : "Arithmetic mean full-year return";
    const comparison = table("Fit-window comparison", ["Measure", ...labels],
      measure("Status", c => html(c.status)) +
      measure("CAGR", c => share(c.fit?.metrics.cagr)) +
      measure("Arithmetic mean full-year return", c => share(c.fit?.metrics.meanCalendarYearReturn)) +
      measure("Maximum drawdown", c => share(c.fit?.metrics.maxDrawdownFraction)) +
      measure("Return standard deviation", c => share(c.fit?.metrics.returnStdDev)) +
      measure("Capital-weighted pair correlation", c => known(c.preferences?.correlation) ? fmt(c.preferences.correlation) : "—"));
    const pairRows = assessed.flatMap(c => (c.fit?.pairCorrelations || []).map(p =>
      '<tr><th scope="row">' + html(p.left) + ' / ' + html(p.right) + '</th><td>' +
      html(c === control ? "Equal-capital control" : c.id) + '</td><td>' + fmt(p.correlation) +
      '</td><td>' + share(p.weight) + '</td></tr>')).join("");
    const pairDetail = pairRows ? '<details class="alloc-more"><summary>Fit-window pair correlations and weights</summary>' +
      table("Matched daily net profit and loss", ["Pair", "Portfolio", "Correlation", "Pair weight"], pairRows) + '</details>' : '';
    const definitions = '<p class="alloc-note">Return standard deviation measures daily return variability. ' +
      'Pair weights use the product of the members’ deployed capital. A dash means the measure is unavailable. ' +
      'The full-year mean uses complete calendar years only.</p>';
    const paper = study.funnel.importedPaperOnly;
    const eligibility = '<p class="alloc-note">' + fmt(study.funnel.strategies.length) + ' strategies have dated review records.' +
      (paper.length ? ' Imported for paper research only: ' + html(paper.join(", ")) + '.' : '') + '</p>';
    const criteria = {growth:growth, drawdown:"Drawdown", smoothness:"Return variability",
      correlation:"Member correlation", familyConcentration:"Family concentration"};
    const preferences = Object.entries(criteria).filter(([key]) => study.weights[key] > 0)
      .map(([key, label]) => label + " (weight " + fmt(study.weights[key]) + ")").join(", ");
    const panelBody = intro + '<p class="alloc-note">Ranked preferences · ' + html(preferences) + '.</p>' +
      chronology + eligibility + '<p class="alloc-note">Peak required margin limits: ' +
      share(study.limits.maxOpeningMarginBps / 10000) + ' of opening cash and ' +
      share(study.limits.utilizationCapBps / 10000) + ' of equity at the same settlement.</p>' +
      reasonsText + comparison + definitions + pairDetail;
    const decision = panel("Portfolio selection decision",
      (study.evidenceKind === "synthetic" ? "Synthetic" : "Historical") + " research comparison · " + study.asOf,
      panelBody, "", "alloc-panel");
    const familyBreach = study.candidates.find(c => c.status === "blocked" && c.reasons.some(r => r.includes("family_")));
    const shown = familyBreach ? [...assessed, familyBreach] : assessed;
    function familyTable(c) {
      const stats = c.concentration;
      if (!stats) return "";
      const rows = Object.entries(stats.familyMemberCounts).map(([family, n]) => {
        const peak = c.replay?.metrics?.peakFamilyMarginShare?.[family];
        return '<tr><th scope="row">' + html(family) + '</th><td>' + fmt(n) + '</td><td>' +
          dollars(stats.deployedEquityByFamily[family]) + ' (' + share(stats.familyCapitalShares[family]) + ')</td><td>' +
          share(peak?.share) + (peak?.date ? '<br>' + html(peak.date) : '') + '</td></tr>';
      }).join("");
      const caption = (c === control ? "Equal-capital control" : c.id) + " · " + c.status;
      return table(caption, ["Economic family", "Members", "Deployed capital (share)", "Peak margin share (date)"], rows);
    }
    const groupTables = shown.map(familyTable).join("");
    if (!groupTables) return decision;
    const limits = study.limits;
    const mandates = ["Family capital share limit " + share(limits.maxFamilyShareBps / 10000)];
    if (known(limits.maxMembersPerFamily)) mandates.push("Member limit per family " + fmt(limits.maxMembersPerFamily));
    if (known(limits.maxFamilyMarginShareBps)) mandates.push("Concurrent family margin limit " + share(limits.maxFamilyMarginShareBps / 10000));
    return decision + panel("Group concentration", "Capital and margin by economic family",
      '<p class="alloc-note">' + html(mandates.join(" · ")) + '.</p><p class="alloc-note">Each family’s margin share uses ' +
      'total required margin at the same settlement in the full replay. Peak dates can differ by family.</p>' + groupTables, "", "alloc-panel");
  }
  function quarterlyReview(record, from, to, panel, all) {
    if (!record) return "";
    const rounds = record.schedule.filter(q => q.effective <= to);
    if (!rounds.length) return "";
    const names = new Map(all.map(s => [s.id, s.name]));
    const shown = rounds.filter((q, i) => i === rounds.length - 1 || rounds[i + 1].effective > from);
    const content = shown.slice().reverse().map((q, i) => {
      const members = Object.entries(q.contracts).filter(([, size]) => size > 0);
      const rows = members.map(([k, size]) => '<tr><th scope="row">' + html(names.get(k) || k) +
        '</th><td>' + fmt(size) + '</td><td>' + (100 * q.weights[k]).toLocaleString("en-US", {maximumFractionDigits: 2}) + '%</td></tr>').join("");
      const funding = '<p class="alloc-note">Decision date ' + html(q.asOf) + ' · Opening equity ' +
        money(q.openingEquity, "USD") + ' · Rebalance cost ' + money(q.cost, "USD") + '</p>';
      const positions = rows ? '<div class="table-wrap"><table><thead><tr><th scope="col">Strategy</th>' +
        '<th scope="col">Planned contracts</th><th scope="col">Share of opening equity</th></tr></thead><tbody>' +
        rows + '</tbody></table></div>' : '<p>Held in cash</p>';
      return '<details class="alloc-more"' + (i === 0 ? ' open' : '') + '><summary>' + html(q.quarter) +
        ' · Effective ' + html(q.effective) + '</summary>' + funding + positions + '</details>';
    }).join("");
    const breaches = record.breaches.filter(b => b.date <= to);
    const stopped = breaches.length ? '<p class="alloc-note"><strong>Replay stopped · ' +
      html(breaches[0].date) + '</strong> · ' + html(breaches.map(b => b.check.replaceAll("_", " ")).join(", ")) +
      '</p>' : "";
    return panel("Quarterly rebalancing", "Contract sizes use account equity at the prior decision.", stopped + content, "", "alloc-panel");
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
    const decision = strategy ? "" : selectionStudy(series.evidence?.portfolioSelection, to, panel) +
      quarterlyReview(series.evidence?.quarterlyRebalance, from, to, panel, all);
    const data = portfolio?.allocation;
    if (!data || data.version !== 1) {
      const equity = marks ? '<dl class="equity-marks">' +
        tile("Opening equity", money(marks.opening,series.currency), marks.from) +
        tile("Closing equity", money(marks.closing,series.currency), marks.to) + '</dl>' : "";
      return decision + panel("Capital and contracts", series.name + (series.currency ? " · " + series.currency : ""),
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
    return decision + search + panel("Capital and contracts", portfolio.name + " · " + pool + " · " + data.currency + " · " + date,
      notice + summary + details, select + charts + collateral, "alloc-panel") + construction;
  }
  const api = {summarize, render};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PerformanceAllocation = api;
})(globalThis);

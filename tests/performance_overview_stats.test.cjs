const {test} = require("node:test");
const assert = require("node:assert/strict");
const {tradeMetrics, marginPeak} = require("../lab/performance/overview-stats.js");

test("INDEX uses independently matched cash observations, and the largest amount need not set peak utilization", () => {
  const series = {currency:"INDEX", times:[1,2,3,4], equity:[1,1,1,1], marginUtilization:{
    marginDiagnostic:"margin", equityDiagnostic:"cash", sampling:"UTC daily peaks", basis:"schedule_scenario"},
    diagnostics:[
      {name:"margin", unit:"USD", times:[1,2,3,4,5], values:[500,200,50,null,5]},
      {name:"cash", unit:"USD", times:[1,2,3,4], values:[2000,400,0,100]},
    ]};
  const m = marginPeak(series, {start:1, end:5});
  assert.deepEqual(m.peak,{time:2, ratio:0.5, margin:200, equity:400});
  assert.equal(m.missing, 3);
  assert.equal(m.matched, 2);
  assert.equal(m.unit, "USD");
  assert.equal(m.basis, "Schedule scenario");
  assert.equal(marginPeak(series,{start:1,end:1}).peak.ratio, 0.25);
});

test("exact intraday matches, date-only daily close, basis priority and no stale marks", () => {
  const day = Date.UTC(2024,0,1);
  const series = {currency:"USD", frequency:"daily", times:[day, day+2, day+4], equity:[200,100,400],
    activity:{rows:[{date:"2024-01-01",marginUsd:80,marginBasis:"broker_requirement",
      intradayMargin:[{time:day+1,marginUsd:999,marginBasis:"broker_requirement"},
        {time:day+2,marginUsd:30,marginBasis:"broker_requirement"},
        {time:day+4,marginUsd:200,marginBasis:"schedule_scenario"}]}]}};
  const m = marginPeak(series,{start:day,end:day+4});
  assert.equal(m.peak.ratio,0.3);
  assert.equal(m.missing,1);
  assert.equal(m.other,1);
  assert.equal(marginPeak({...series,currency:"INDEX"},{start:day,end:day+4}).peak, undefined);
});

test("complete months count zero activity, flats count as closes, returns are equal weighted", () => {
  const at = (m,d) => Date.UTC(2024,m-1,d);
  const range = {start:at(1,1), end:at(3,12)};
  const analysis = {months:[{year:2024,month:1,coverage:"full"},{year:2024,month:2,coverage:"full"},
    {year:2024,month:3,coverage:"partial"}]};
  const series = {frequency:"daily", trades:[{time:at(1,2),pnl:50,capitalBase:100},
    {time:at(1,2),pnl:-20,netReturnFraction:-0.2},{time:at(3,9),pnl:0,capitalBase:50}],
    tradeReturnBasis:"Entry capital", tradeSummary:{closedTrades:3}};
  const measure = override => tradeMetrics({...series,...override},analysis,range);
  const r = measure({});
  assert.equal(r.frequency,1);
  assert.equal(r.winRate,1/3);
  assert.ok(Math.abs(r.expectancy - 0.1)<1e-14);
  assert.equal(r.months.get("2024-02"),0);
  const partial = measure({evidence:{sourceHorizon:{tradeCoverage:"partial"}}});
  for (const key of ["expectancy","frequency","winRate"]) assert.equal(partial[key],null);
  assert.equal(measure({tradeSummary:{count:4}}).frequency,null);
  assert.equal(measure({trades:series.trades.map(({capitalBase,...other})=>other)}).expectancy,null);
  assert.equal(measure({tradeSummary:{count:0}, trades:[]}).frequency,0);
  assert.equal(measure({tradeSummary:{count:0}, trades:[]}).winRate,null);
  assert.equal(measure({trades:undefined}).frequency,null);
});

test("whole-account trade impact uses prior full-history cash marks without mixing bases", () => {
  const s = {kind:"portfolio", frequency:"daily", currency:"INDEX",
    tradeSummary:{currency:"USD", closedTrades:2},
    trades:[{time:14400000, pnl:10, entryTime:3600000, netReturnFraction:.9},
      {time:18000000, pnl:-20, holdingHours:1}],
    tradeReturnBasis:"Trade capital",
    marginUtilization:{equityDiagnostic:"Account cash"},
    diagnostics:[{name:"Account cash", unit:"USD", times:[0,3600000,7200000,10800000,14400000,18000000],
      values:[100,500,200,300,1000,2000]}]};
  const run = (row = s) => tradeMetrics(row, {months:[]}, {start:14400000, end:18000000});
  const first = run();
  assert.equal(first.expectancy,null);
  assert.equal(first.cashExpectancy,-5);
  assert.equal(first.matched,2);
  assert.equal(first.inferred,1);
  assert.equal(first.longestLag,3600000);
  assert.ok(Math.abs(first.accountImpact - ((10/100)-20/300)/2)<1e-12);
  assert.equal(run({...s, tradeSummary:{currency:"EUR", closedTrades:2}}).accountImpact,null);
  assert.equal(run({...s, diagnostics:[{...s.diagnostics[0], values:[100,500,200,null,1000,2000]}]}).accountImpact,null);
  assert.equal(run({...s, trades:s.trades.map(t=>({...t,netReturnFraction:t.pnl/100}))}).expectancy,-0.05);
  assert.equal(run({...s, evidence:{tradeCoverage:"partial"}}).cashExpectancy,null);
});

test("select by exit inclusive, retain cash units and distinguish zero from no closes", () => {
  const {render} = require("../lab/performance/overview-stats.js");
  const analysis = {months:[], years:[], drawdown:[], summary:{}, meta:{gaps:[]}};
  const formats = {escape:String, pct:v => (100*v).toFixed(2)+"%", decimal:v => v.toFixed(2),
    count:String, panel:(_, __, body) => body, statList:JSON.stringify, linkView:() => ""};
  const exits = [{entryTime:0,time:2,pnl:10}, {entryTime:1,time:3,pnl:-10}, {entryTime:1,time:4,pnl:50}];
  for (const kind of ["portfolio","strategy"]) {
    const s = {kind,currency:"INDEX",trades:exits,tradeSummary:{currency:"USD",count:3}};
    const card = (range, overrides={}) => render({...s,...overrides},analysis,range,formats)
      .split('data-overview-stat="expectancy"')[1].split("</details>")[0];
    assert.match(card({start:2,end:3}), /<strong>0.00 USD<\/strong>/);
    assert.match(card({start:2,end:3}), /[Pp]ercentage unavailable/);
    assert.match(card({start:1,end:1}), /<strong>Unavailable<\/strong>.*No closed trades/);
    assert.match(card({start:2,end:2}, {evidence:{tradeCoverage:"partial"}}), /Unavailable.*Partial dated ledger/);
    const exact = {tradeReturnBasis:"Entry capital",trades:exits.map(t=>({...t,capitalBase:100}))};
    assert.match(card({start:2,end:3},exact), /<strong>0.00%<\/strong>/);
    assert.match(card({start:3,end:3},exact), /<strong>-10.00%<\/strong>/);
  }
});

test("marked account fallback requires prior positive equity in the P&L currency", () => {
  const s = {kind:"strategy", currency:"USD", times:[0,2,4], equity:[200,500,600],
    tradeAccountEquityBasis:"marked_account", tradeSummary:{count:1},
    trades:[{entryTime:2,time:4,pnl:10}]};
  const metric = overrides => tradeMetrics({...s,...overrides},{months:[]},{start:4,end:4});
  assert.equal(metric({}).accountImpact,.05);
  for (const change of [{tradeSummary:{currency:"EUR",count:1}}, {equity:[0,500,600]},
    {tradeAccountEquityBasis:undefined}, {trades:[{entryTime:0,time:4,pnl:10}]}])
    assert.equal(metric(change).accountImpact,null);
  assert.equal(metric({tradeAccountEquityBasis:undefined,marginUtilization:{marginDiagnostic:"Margin"}}).accountImpact,.05);
});

test("amount expectancy retains a small residual between large offsetting trades", () => {
  const s = {tradeSummary:{count:3},trades:[1e16,1,-1e16].map((pnl,time)=>({time,pnl}))};
  assert.equal(tradeMetrics(s,{months:[]},{start:0,end:2}).cashExpectancy,1/3);
});

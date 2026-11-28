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

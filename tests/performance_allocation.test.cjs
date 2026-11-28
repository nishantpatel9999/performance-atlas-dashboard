const {test} = require('node:test');
const assert = require('node:assert/strict');
const {summarize, render} = require('../lab/performance/allocation.js');
const data = {version:1,currency:'USD',cashModel:'pooled',fundingDate:'2020-01-01',startingFunding:900,
  snapshots:[{date:'2020-01-01',cumulativeDeposits:900,accountEquity:915,members:[
    {strategyId:'a',sizingBudget:800,configuredContracts:4},{strategyId:'b',sizingBudget:700,configuredContracts:3}]},
    {date:'2020-02-01',members:[]}],
  observations:[{date:'2020-01-06',time:'2020-01-06T12:00:00Z',grossContracts:4,byStrategy:{a:4,b:0}},
    {date:'2020-01-07',time:'2020-01-07T12:00:00Z',grossContracts:3,byStrategy:{a:0,b:3}},
    {date:'2020-01-08',time:'2020-01-08T12:00:00Z',byStrategy:{a:1}}]};
const s=(from,to,id=null)=>summarize(data,from,to,id);
test('separates funding, budgets, planned counts and concurrent quantities',()=>{
  const m=s('2020-01-01','2020-01-07');
  assert.deepEqual([m.starting,m.budget,m.configured,m.stat.last,m.stat.peak],[900,1500,7,3,4]);
  assert.deepEqual(m.rows.map(r=>[r.open,r.peak]),[[0,4],[3,3]]);
});
test('does not roll omitted amounts forward or add partial totals',()=>{
  const m=s('2020-01-01','2020-01-08');
  assert.equal(m.stat.last,null); assert.equal(m.stat.known,2); assert.equal(m.stat.count,3);
  assert.equal(m.rows[1].open,null); assert.equal(m.rows[0].open,1);
  const partial = {...data,snapshots:[{date:'2020-01-01',members:[{strategyId:'a',sizingBudget:0}]}]};
  const r=summarize(partial,'2020-01-01','2020-01-07');
  assert.equal(r.configured,null); assert.equal(r.budget,0);
});
test('filters timing and distinguishes missing and zero',()=>{
  assert.equal(s('2019-01-01','2019-02-01').starting,null);
  assert.equal(s('2019-01-01','2019-02-01').budget,null);
  assert.equal(s('2020-02-01','2020-02-01').budget,0);
  assert.equal(s('2020-02-01','2020-02-01').stat.peak,null);
  const r=s('2020-01-07','2020-01-07','a');
  assert.equal(r.stat.peak,0); assert.equal(r.budget,800); assert.equal(r.stat.count,1);
});
test('strategy context uses chosen book and escapes source names',()=>{
  const strategy={id:'a',name:'A',kind:'strategy'};
  const p={id:'p',name:'First book',kind:'portfolio',allocation:data};
  const q={...p,id:'q',name:'Other book'};
  const panel=(name,sub,body,actions)=>[name,sub,body,actions].join(' ');
  const output=render({all:[strategy,p,q],series:strategy,preferred:'q',from:'2020-01-06',to:'2020-01-07',panel,jump:()=>''});
  assert.match(output,/Other book · Shared cash pool/); assert.match(output,/value="q" selected/);
  assert.match(output,/Strategy sizing budget/); assert.doesNotMatch(output,/Starting funding/);
  const full=render({all:[{...strategy,name:'<script>'},p],series:p,from:'2020-01-06',to:'2020-01-07',panel,jump:()=>''});
  assert.match(full,/&lt;script&gt;/); assert.doesNotMatch(full,/<script>/);
});
test('valid observations-only bundles do not imply cash funding or configured membership',()=>{
  const result = summarize({observations:data.observations}, '2020-01-01','2020-01-07');
  assert.equal(result.configured,null); assert.equal(result.budget,null);
  assert.equal(result.starting,null); assert.equal(result.stat.peak,4);
});

test('equal target and achieved shares use different denominators and respect the planning date',()=>{
  const equalTarget={asOf:'2020-03-01',currency:'USD',mode:'whole_contract',targetPerMember:100,
    members:[{id:'alpha',quantity:2,budget:80},{id:'beta',quantity:3,budget:90}],policy:'<untrusted>'};
  const series={id:'p',name:'Example',kind:'portfolio',evidence:{equalTarget}};
  const output=to=>render({all:[series],series,to,from:'2020-01-01',panel:(...args)=>args.join(' '),jump:()=>''});
  assert.doesNotMatch(output('2020-02-29'),/47.06%|52.94%|\$170/);
  const result=output('2020-03-02');
  for(const expected of ['50%', '47.06%', '52.94%', '$170','2.94 pp','&lt;untrusted&gt;']) assert.ok(result.includes(expected),expected);
  series.times=[Date.UTC(2020, 1, 29)];
  assert.match(output('2020-02-29'),/retrospective sizing plan/);
  equalTarget.members.forEach(m=>{m.quantity=0;m.budget=0;});
  assert.match(output('2020-03-02'),/No budget was assigned/);
});

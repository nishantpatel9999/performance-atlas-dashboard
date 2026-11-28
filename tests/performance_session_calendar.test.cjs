const test = require("node:test");
const assert = require("node:assert/strict");
const {sessionSeries} = require("../lab/performance/details.js");
test("session labels preserve overnight assignments and require explicit compatible evidence", () => {
  const times = [Date.UTC(2024,0,1,22), Date.UTC(2024,0,2,22)];
  const base = {frequency:"daily", times, equity:[100,105], evidence:{sessionCalendar:"TEST"}};
  assert.equal(sessionSeries(base), null);
  const marked = {...base,evidence:{...base.evidence,markSessionDates:["2024-01-02","2024-01-03"]}};
  assert.deepEqual(sessionSeries(marked).times, [Date.UTC(2024,0,2), Date.UTC(2024,0,3)]);
  assert.deepEqual(marked.times,times);
  for(const labels of [["2024-02-31","2024-03-03"],["2024-01-02","2024-01-02"],[]]) {
    assert.equal(sessionSeries({...base,evidence:{...base.evidence,markSessionDates:labels}}),null);
  }
});

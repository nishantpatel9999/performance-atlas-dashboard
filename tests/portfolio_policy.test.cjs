const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const window = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../lab/performance/portfolio-policy.js"), "utf8"), {window});
const {currentPolicy, render} = window.PortfolioPolicy;

test("portfolio limits use the effective matched-equity ceiling", () => {
  for (const limit of [.8, .75, .35]) {
    const row = {value: .76, status: .76 > limit ? "failed" : "verified", limit};
    const policy = {policyId: "atlas-firm-limits-v2", status: row.status, margin: row, deposits: row, drawdown: row};
    const series = {evidence: {historicalPolicy: policy}};
    assert.equal(currentPolicy(series), policy);
    const output = render(series, String);
    assert.ok(output.includes("Required margin / same-time equity"));
    assert.ok(output.includes("of " + (limit * 100) + "% limit"));
  }
});

test("an archived or absent assessment cannot supply the current verdict", () => {
  for (const historicalPolicy of [undefined, {policyId: "atlas-firm-limits-v1", status: "failed"}]) {
    const series = {evidence: {historicalPolicy}};
    assert.equal(currentPolicy(series), null);
    assert.match(render(series, String), /Current policy unverified/);
  }
});

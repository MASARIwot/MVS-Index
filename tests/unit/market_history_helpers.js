const assert = require("node:assert/strict");
const api = require("../../src/mvs_index/site/public/market-history.js");

const rows = [
  { session_date: "2026-12-25", value: "129.052419", stale: true },
  { session_date: "2024-12-23", value: "100.000000", stale: false },
  { session_date: "2026-11-25", value: "120.000000", stale: false },
  { session_date: "2026-11-24", value: "119.000000", stale: false },
  { session_date: "2026-12-24", value: null, stale: false },
];
const original = JSON.stringify(rows);
const stored = api.storedSessions(rows);
assert.deepEqual(
  stored.map((row) => row.session_date),
  ["2024-12-23", "2026-11-24", "2026-11-25", "2026-12-24", "2026-12-25"],
);
assert.equal(JSON.stringify(rows), original);
assert.deepEqual(
  api.filterSessions(stored, "1m").map((row) => row.session_date),
  ["2026-11-25", "2026-12-24", "2026-12-25"],
);
assert.equal(api.filterSessions(stored, "3m").length, 4);
assert.equal(api.filterSessions(stored, "1y").length, 4);
assert.deepEqual(api.filterSessions(stored, "all"), stored);
assert.deepEqual(api.filterSessions([], "1m"), []);

const monthEnd = [
  { session_date: "2024-02-28", value: "1" },
  { session_date: "2024-02-29", value: "2" },
  { session_date: "2024-03-31", value: "3" },
];
assert.deepEqual(api.filterSessions(monthEnd, "1m"), monthEnd.slice(1));

const weekend = [
  { session_date: "2026-12-18", value: "128" },
  { session_date: "2026-12-21", value: "129" },
];
assert.equal(api.nearestSession(weekend, api.sessionTime("2026-12-19")), 0);
assert.equal(api.nearestSession(weekend, api.sessionTime("2026-12-20")), 1);
assert.equal(api.nearestSession(weekend, api.sessionTime("2027-01-01")), 1);
assert.equal(api.nearestSession(weekend, api.sessionTime("2020-01-01")), 0);
assert.equal(api.nearestSession([], 0), -1);

assert.equal(api.date("2026-12-25"), "25 грудня 2026");
assert.equal(api.money("129.052419", "USD"), "129,05 USD");
assert.equal(api.money(0, "USD"), "0,00 USD");
assert.equal(api.money(null, "USD"), "немає");
assert.equal(api.percent("-0.0002684"), "-0,03%");
assert.equal(api.percent(null), "немає");
assert.equal(api.plainNumber(null), "немає");
assert.equal(api.staleLabel(rows[0]), "Застарілі дані");
assert.equal(api.staleLabel(rows[1]), "Без позначки застарілості");

console.log("market history helpers ok");

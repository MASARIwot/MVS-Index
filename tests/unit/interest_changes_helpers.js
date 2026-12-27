const assert = require("assert");
const {
  InterestHistory,
  InterestComparison,
} = require("../../src/mvs_index/site/public/interest-changes-model.js");

const TRENDING = "anilist_trending";
const POPULARITY = "anilist_popularity";

function snapshots(id, values, source = TRENDING, kind = "anime") {
  return Object.entries(values).map(([day, value]) => ({
    title_id: id,
    title: `Title ${id}`,
    kind,
    source,
    value: value === null ? null : String(value),
    snapshot_date: day.length === 2 ? `2026-12-${day}` : day,
    poster_url: `/posters/${id}.jpg`,
  }));
}

const data = [
  ...snapshots(1, { 23: 40, 26: 59, 27: 377 }),
  ...snapshots(2, { 26: 0, 27: 11 }),
  ...snapshots(3, { 23: 448, 27: 2757 }),
  ...snapshots(4, { 27: 20 }),
  ...snapshots(5, { 26: 100, 27: 50 }),
  ...snapshots(6, { 26: 200, 27: 150 }),
  ...snapshots(7, { 26: 10, 27: 10 }),
  ...snapshots(8, { 26: 100, 27: 150 }),
  ...snapshots(9, { 26: 100, 27: 150 }),
  ...snapshots(10, { 26: 0, 27: 0 }),
  ...snapshots(11, { 23: 5, 24: 8 }),
  ...snapshots(12, { 26: null, 27: 4 }),
  ...snapshots(1, { 23: 1000, 26: 1100, 27: 1200 }, POPULARITY),
  ...snapshots(2, { 26: 0, 27: 6719 }, POPULARITY),
  ...snapshots(3, { 23: 448, 27: 2757 }, POPULARITY),
  ...snapshots(20, { 20: 1, 28: 9999 }, "steam", "game"),
  ...snapshots(21, { 19: 1, 29: 9999 }, TRENDING, "game"),
];

const ids = (entries) => entries.map((entry) => entry.title.id);
const history = new InterestHistory(data);
assert.strictEqual(history.firstDay, "2026-12-23");
assert.strictEqual(history.lastDay, "2026-12-27");
assert.deepStrictEqual(history.periods().map((period) => period.key), ["day", "all"]);
assert.deepStrictEqual(
  history.periods().map(({ start, end }) => [start, end]),
  [["2026-12-26", "2026-12-27"], ["2026-12-23", "2026-12-27"]],
);

const daily = new InterestComparison(data, TRENDING, "2026-12-26", "2026-12-27").calculate();
assert.deepStrictEqual(ids(daily.growth), [1, 8, 9, 2]);
assert.deepStrictEqual(ids(daily.decline), [6, 5]);
assert.deepStrictEqual(ids(daily.unchanged), [7, 10]);
assert.strictEqual(daily.comparableCount, 8);
assert.deepStrictEqual(ids(daily.insufficient).sort((a, b) => a - b), [3, 4, 11, 12]);

const blue = daily.growth[0];
assert.strictEqual(blue.change, 318);
assert.strictEqual(blue.title.posterUrl, "/posters/1.jpg");
assert.ok(Math.abs(blue.percentage - (318 / 59) * 100) < 1e-9);

const zero = daily.growth.find((entry) => entry.title.id === 2);
assert.strictEqual(zero.startValue, 0);
assert.strictEqual(zero.change, 11);
assert.strictEqual(zero.percentage, null);

const returning = daily.insufficient.find((entry) => entry.title.id === 3);
assert.deepStrictEqual(returning.available, [
  { day: "2026-12-23", value: 448 },
  { day: "2026-12-27", value: 2757 },
]);
assert.strictEqual(returning.change, null);

const stale = daily.insufficient.find((entry) => entry.title.id === 11);
assert.strictEqual(stale.endValue, null);
assert.deepStrictEqual(stale.latest, { day: "2026-12-24", value: 8 });

const all = new InterestComparison(history, TRENDING, "2026-12-23", "2026-12-27").calculate();
assert.deepStrictEqual(ids(all.growth), [3, 1]);
assert.strictEqual(all.growth[0].change, 2309);

const popularity = new InterestComparison(history, POPULARITY, "2026-12-26", "2026-12-27").calculate();
assert.deepStrictEqual(ids(popularity.growth), [1]);
assert.deepStrictEqual(ids(popularity.flagged), [2]);
assert.strictEqual(popularity.flagged[0].change, 6719);
assert.strictEqual(popularity.comparableCount, 2);

assert.deepStrictEqual(
  history.points(1, TRENDING, "2026-12-23", "2026-12-27").map((point) => point.value),
  [40, null, null, 59, 377],
);
assert.deepStrictEqual(
  history.points(10, TRENDING, "2026-12-26", "2026-12-27").map((point) => point.value),
  [0, 0],
);

const missingPrevious = new InterestComparison(history, TRENDING, "2026-12-22", "2026-12-23").calculate();
assert.strictEqual(missingPrevious.startMissing, true);
assert.strictEqual(missingPrevious.comparableCount, 0);
assert.strictEqual(missingPrevious.insufficient.length, history.titles.size);

const single = new InterestHistory(snapshots(1, { 27: 0 }));
const singleResult = new InterestComparison(single, TRENDING, "2026-12-27", "2026-12-27").calculate();
assert.strictEqual(singleResult.comparableCount, 0);
assert.strictEqual(singleResult.insufficient[0].latest.value, 0);
assert.deepStrictEqual(new InterestHistory([]).periods(), []);

const sixDays = new InterestHistory(snapshots(1, { 21: 1, 27: 2 }));
assert.ok(!sixDays.periods().some((period) => period.key === "week"));
const week = new InterestHistory(snapshots(1, { 20: 1, 27: 2 }));
assert.deepStrictEqual(
  week.periods().find((period) => period.key === "week"),
  { key: "week", label: "7 днів", start: "2026-12-20", end: "2026-12-27" },
);

const newYear = new InterestHistory(snapshots(1, { "2026-12-31": 3, "2027-01-01": 5 }));
assert.strictEqual(newYear.periods()[0].start, "2026-12-31");

const invalid = new InterestHistory([
  ...snapshots(1, { 27: "" }),
  ...snapshots(2, { "2026-02-30": 3 }),
  ...snapshots(3, { 27: "abc" }),
]);
assert.strictEqual(invalid.titles.size, 0);
assert.throws(() => new InterestComparison(data, "steam", "2026-12-26", "2026-12-27"));

console.log("interest changes ok");

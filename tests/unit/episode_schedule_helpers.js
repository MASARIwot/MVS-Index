const assert = require("node:assert/strict");
const api = require("../../src/mvs_index/site/public/episode-schedule.js");

assert.equal(api.dayKey("2026-12-26T23:30:00Z"), "2026-12-27");
assert.equal(api.formatClock("2026-12-26T23:30:00Z"), "00:30");
assert.equal(api.formatClock("2027-07-01T12:00:00Z"), "14:00");
assert.equal(api.formatClock("2027-07-01T12:00:15Z"), "14:00:15");

const now = Date.parse("2026-12-26T10:00:00Z");
assert.equal(api.countdown("2026-12-28T13:00:00Z", now), "через 2 дн. 3 год.");
assert.equal(api.countdown("2026-12-26T12:05:00Z", now), "через 2 год. 5 хв.");
assert.equal(api.countdown("2026-12-26T10:01:05Z", now), "через 1 хв. 5 с");
assert.equal(api.countdown("2026-12-26T10:00:00Z", now), "Запланований час настав");
assert.equal(api.countdown("2026-12-26T09:00:00Z", now), "Запланований час настав");

const later = { title_en: "Later", episode: 3, airing_at: "2026-12-27T10:00:00Z", media_id: 1 };
const first = { title_en: "First", episode: 1, airing_at: "2026-12-26T11:00:00Z", media_id: 1 };
const second = { title_en: "First", episode: 2, airing_at: "2026-12-26T11:00:00Z", media_id: 1 };
assert.deepEqual(
  api.storedEpisodes([
    later,
    second,
    first,
    { ...first, airing_at: null },
    { ...first, airing_at: "2026-12-26T11:00:00" },
    { ...first, episode: null },
    { ...first, title_en: "" },
  ]),
  [first, second, later],
);

console.log("episode schedule helpers ok");

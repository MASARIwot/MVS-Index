const assert = require("node:assert/strict");
const api = require("../../src/mvs_index/site/public/title-page.js");

function snap(date, source, value) {
  return { snapshot_date: date, source, value };
}

const emptyPayload = {
  history: [],
  calendar: [],
  headlines: [],
  companies: [],
};

assert.deepEqual(api.titleMetricPoints(emptyPayload.history, "popularity"), []);
assert.equal(api.titleChartReady(emptyPayload.history, "popularity"), false);
assert.equal(api.titleHistoryCopy(emptyPayload.history, "popularity"), "Збереженої історії ще немає.");
assert.deepEqual(api.titleFeedItems(emptyPayload), []);
assert.equal(api.titleShowsCompany(emptyPayload), false);
assert.equal(api.titleEmptyFeedCopy(), "Збережених подій для цього тайтла ще немає.");

const oneDay = {
  history: [snap("2026-12-23", "anilist_popularity", "2681.0000"), snap("2026-12-23", "anilist_trending", "48")],
  calendar: [],
  headlines: [],
  companies: [],
};
const onePoints = api.titleMetricPoints(oneDay.history, "popularity");
assert.equal(onePoints.length, 1);
assert.equal(onePoints[0].value, 2681);
assert.equal(api.titleChartReady(oneDay.history, "popularity"), false);
assert.equal(
  api.titleHistoryCopy(oneDay.history, "popularity"),
  "Збережено 1 день. Лінію зміни ще не можна намалювати.",
);
assert.equal(api.titleChartSeries(oneDay.history, "popularity").length, 1);
const oneFeed = api.titleFeedItems(oneDay);
assert.equal(oneFeed.length, 2);
assert.equal(oneFeed[0].kind, "appearance");
assert.equal(oneFeed[0].date, "2026-12-23");

const several = {
  history: [
    snap("2026-12-23", "anilist_popularity", "1026937"),
    snap("2026-12-24", "anilist_popularity", "1027100"),
    snap("2026-12-25", "anilist_popularity", "1027496"),
    snap("2026-12-23", "anilist_trending", "17"),
    snap("2026-12-24", "anilist_trending", "20"),
    snap("2026-12-25", "anilist_trending", "23"),
  ],
  calendar: [],
  headlines: [],
  companies: [],
};
assert.equal(api.titleChartReady(several.history, "popularity"), true);
assert.equal(api.titleMetricPoints(several.history, "popularity").length, 3);
assert.deepEqual(
  api.titleChartSeries(several.history, "popularity").map((item) => item.session_date),
  ["2026-12-23", "2026-12-24", "2026-12-25"],
);
const severalFeed = api.titleFeedItems(several);
assert.equal(severalFeed[0].date, "2026-12-25");
assert.equal(severalFeed[0].kind, "change");
assert.equal(severalFeed.at(-1).kind, "appearance");
assert.equal(severalFeed.at(-1).date, "2026-12-23");
const popularityRange = api.titleYRange("popularity", api.titleMetricPoints(several.history, "popularity"));
assert.ok(popularityRange[0] > 0);
assert.ok(popularityRange[0] > 1000000);
assert.match(api.titleScaleNote("popularity"), /не від нуля/);
assert.equal(api.titleScaleNote("trending"), "");
const trendingRange = api.titleYRange("trending", api.titleMetricPoints(several.history, "trending"));
assert.equal(trendingRange[0], 0);

const gapped = {
  history: [
    snap("2026-12-20", "anilist_popularity", "100"),
    snap("2026-12-24", "anilist_popularity", "120"),
    snap("2026-12-20", "anilist_trending", "4"),
    snap("2026-12-24", "anilist_trending", "9"),
  ],
  calendar: [],
  headlines: [],
  companies: [],
};
const gapSeries = api.titleChartSeries(gapped.history, "popularity");
assert.deepEqual(
  gapSeries.map((item) => [item.session_date, item.value]),
  [
    ["2026-12-20", 100],
    ["2026-12-21", null],
    ["2026-12-22", null],
    ["2026-12-23", null],
    ["2026-12-24", 120],
  ],
);
assert.equal(gapSeries.at(-1).session_date, "2026-12-24");
const gapFeed = api.titleFeedItems(gapped);
assert.equal(
  gapFeed.some((item) => item.kind === "change"),
  false,
);
assert.deepEqual(
  gapFeed.filter((item) => item.metric === "popularity").map((item) => [item.kind, item.date, item.value]),
  [
    ["appearance", "2026-12-24", 120],
    ["appearance", "2026-12-20", 100],
  ],
);

const calendarPayload = {
  history: [],
  calendar: [{ event_date: "2026-12-26", kind: "season_finale" }],
  headlines: [],
  companies: [],
};
const calendarFeed = api.titleFeedItems(calendarPayload);
assert.equal(calendarFeed.length, 1);
assert.equal(calendarFeed[0].kind, "calendar");
assert.equal(calendarFeed[0].date, "2026-12-26");

const headlinePayload = {
  history: [],
  calendar: [],
  headlines: [
    {
      headline: "Black Clover Season 2 ‒ Episode 182",
      url: "https://www.animenewsnetwork.com/news/2026-12-21/black-clover",
      source: "Anime News Network",
      published_at: "2026-12-21T14:30:00+00:00",
    },
  ],
  companies: [],
};
const headlineFeed = api.titleFeedItems(headlinePayload);
assert.equal(headlineFeed.length, 1);
assert.equal(headlineFeed[0].kind, "headline");
assert.equal(headlineFeed[0].headline.headline, "Black Clover Season 2 ‒ Episode 182");

const mixed = {
  history: several.history,
  calendar: [{ event_date: "2026-12-26", kind: "season_finale" }],
  headlines: headlinePayload.headlines,
  companies: [],
};
const mixedFeed = api.titleFeedItems(mixed);
assert.equal(mixedFeed[0].kind, "calendar");
assert.equal(mixedFeed[0].date, "2026-12-26");
assert.equal(mixedFeed.at(-1).kind, "headline");
assert.equal(api.titleShowsCompany(mixed), false);
assert.equal(api.titleShowsCompany({ companies: [{ symbol: "7974.T" }] }), true);

console.log("title page helpers ok");

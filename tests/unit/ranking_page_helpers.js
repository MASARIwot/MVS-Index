const assert = require("node:assert/strict");
const api = require("../../src/mvs_index/site/public/ranking-page.js");

function snap(titleId, title, date, source, value, poster) {
  return {
    title_id: titleId,
    title,
    kind: "anime",
    source,
    value,
    snapshot_date: date,
    poster_url: poster || null,
  };
}

const emptyMentions = { items: [] };
const emptyHistory = { items: [] };

assert.equal(api.latestSnapshotDate(emptyMentions, emptyHistory), "");
assert.deepEqual(api.storedAnimeTitles(emptyMentions, emptyHistory), []);
assert.deepEqual(api.rankedTitles([], "popularity"), []);
assert.equal(api.emptyRankingCopy(), "Знімків AniList ще немає.");
assert.equal(api.snapshotDayCount(emptyHistory), 0);
assert.equal(api.snapshotDayCount(emptyHistory, emptyMentions), 0);
assert.equal(api.historyCopy(0, false), "Знімків AniList ще немає.");
assert.equal(api.COMPARE_LIMIT, 5);

const mentions = {
  items: [
    snap(1, "Attack on Titan", "2026-12-25", "anilist_popularity", "1093793"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_trending", "40"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_popularity", "1027496"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_trending", "23"),
    snap(3, "Firefly Wedding", "2026-12-25", "anilist_popularity", "2681"),
    snap(3, "Firefly Wedding", "2026-12-25", "anilist_trending", "394"),
    snap(4, "Steam Game", "2026-12-25", "steam", "10"),
  ],
};
mentions.items[6].kind = "game";

const history = {
  items: [
    snap(1, "Attack on Titan", "2026-12-23", "anilist_popularity", "1093124"),
    snap(1, "Attack on Titan", "2026-12-24", "anilist_popularity", "1093480"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_popularity", "1093793"),
    snap(1, "Attack on Titan", "2026-12-23", "anilist_trending", "30"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_trending", "40"),
    snap(2, "Demon Slayer", "2026-12-23", "anilist_popularity", "1026937"),
    snap(2, "Demon Slayer", "2026-12-24", "anilist_popularity", "1027100"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_popularity", "1027496"),
    snap(3, "Firefly Wedding", "2026-12-25", "anilist_popularity", "2681"),
    snap(3, "Firefly Wedding", "2026-12-25", "anilist_trending", "394"),
  ],
};

const titles = api.storedAnimeTitles(mentions, history);
assert.equal(titles.length, 3);
assert.equal(api.latestSnapshotDate(mentions, history), "2026-12-25");
const latest = api.latestSnapshotTitles(titles, "2026-12-25");
const popularity = api.rankedTitles(latest, "popularity");
assert.deepEqual(
  popularity.map((item) => item.title),
  ["Attack on Titan", "Demon Slayer", "Firefly Wedding"],
);
const trending = api.rankedTitles(latest, "trending");
assert.deepEqual(
  trending.map((item) => item.title),
  ["Firefly Wedding", "Attack on Titan", "Demon Slayer"],
);
assert.equal(api.rankingIntro("popularity").includes("популярністю"), true);
assert.equal(api.rankingIntro("trending").includes("трендом"), true);
assert.equal(
  api.rankCaption(3, "2026-12-25", "25 грудня 2026"),
  "Місце серед 3 збережених тайтлів. Це не весь каталог AniList. Знімок 25 грудня 2026.",
);

const titan = titles.find((item) => item.titleId === 1);
const firefly = titles.find((item) => item.titleId === 3);
assert.equal(api.titleMetricPoints(history, titan, "popularity").length, 3);
assert.equal(api.titleMetricPoints(history, firefly, "popularity").length, 1);
assert.equal(api.titleChartSeries(history, firefly, "popularity").length, 1);
assert.equal(api.titleChartSeries(history, firefly, "popularity")[0].value, 2681);

const gapped = api.titleChartSeries(history, titan, "trending");
assert.deepEqual(
  gapped.map((item) => [item.session_date, item.value]),
  [
    ["2026-12-23", 30],
    ["2026-12-24", null],
    ["2026-12-25", 40],
  ],
);

let selected = [];
selected = api.addCompareTitle(selected, titan);
selected = api.addCompareTitle(selected, firefly);
selected = api.addCompareTitle(selected, titles.find((item) => item.titleId === 2));
assert.equal(selected.length, 3);
selected = api.addCompareTitle(selected, titan);
assert.equal(selected.length, 3);
const extras = [
  { title: "A", titleId: 11 },
  { title: "B", titleId: 12 },
  { title: "C", titleId: 13 },
];
for (const extra of extras) {
  selected = api.addCompareTitle(selected, extra);
}
assert.equal(selected.length, 5);
selected = api.addCompareTitle(selected, { title: "D", titleId: 14 });
assert.equal(selected.length, 5);

const compare = api.compareChartData(history, [titan, firefly], "popularity");
assert.equal(compare.series.length, 1);
assert.equal(compare.series[0].title.title, "Attack on Titan");
assert.equal(compare.oneDay.length, 1);
assert.equal(compare.oneDay[0].title.title, "Firefly Wedding");
assert.equal(compare.oneDay[0].points[0].value, 2681);
assert.deepEqual(compare.series[0].values, [1093124, 1093480, 1093793]);

const gapCompare = api.compareChartData(history, [titan], "trending");
assert.deepEqual(gapCompare.days, ["2026-12-23", "2026-12-24", "2026-12-25"]);
assert.deepEqual(gapCompare.series[0].values, [30, null, 40]);

assert.equal(api.compareLineReady(history, [firefly], "popularity"), false);
assert.equal(api.compareLineReady(history, [titan, firefly], "popularity"), true);
assert.equal(
  api.oneDayCompareCopy("Firefly Wedding", "25 грудня 2026", "2 681", "popularity").includes(
    "Лінію зміни ще не можна намалювати.",
  ),
  true,
);
const popularityRange = api.rankingYRange("popularity", compare);
assert.equal(popularityRange[0] > 1000000, true);
assert.equal(popularityRange[1] > popularityRange[0], true);
assert.equal(api.rankingYRange("trending", gapCompare)[0], 0);
assert.equal(
  api.rankingScaleNote("popularity"),
  "Шкала популярності в межах збережених значень обраних тайтлів і не від нуля.",
);
assert.equal(api.rankingScaleNote("trending"), "");
assert.equal(api.isStoredPosterPath("/posters/21.jpg"), true);
assert.equal(api.isStoredPosterPath("https://s4.anilist.co/file.jpg"), false);

const candidates = api.compareCandidates(history, titles, [titan], "popularity");
assert.equal(
  candidates.some((item) => item.titleId === 1),
  false,
);
assert.equal(
  candidates.some((item) => item.titleId === 3),
  true,
);

const steamOnlyLatest = {
  items: [
    {
      title_id: 9,
      title: "Counter-Strike 2",
      kind: "game",
      source: "steam",
      value: "18422",
      snapshot_date: "2026-12-26",
      poster_url: null,
    },
  ],
};
const historyOnlyAnime = {
  items: [
    snap(1, "Attack on Titan", "2026-12-25", "anilist_popularity", "1093793"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_trending", "40"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_popularity", "1027496"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_trending", "23"),
  ],
};
const fallbackTitles = api.storedAnimeTitles(steamOnlyLatest, historyOnlyAnime);
const fallbackDate = api.latestSnapshotDate(steamOnlyLatest, historyOnlyAnime);
assert.equal(fallbackDate, "2026-12-25");
assert.deepEqual(
  api.rankedTitles(api.latestSnapshotTitles(fallbackTitles, fallbackDate), "popularity").map(
    (item) => item.title,
  ),
  ["Attack on Titan", "Demon Slayer"],
);

const mentionsOnly = {
  items: [
    snap(1, "Attack on Titan", "2026-12-25", "anilist_popularity", "1093793"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_trending", "40"),
  ],
};
assert.equal(api.snapshotDayCount(emptyHistory, mentionsOnly), 1);
const recoveredHistory = api.rankingHistory(emptyHistory, mentionsOnly);
assert.equal(recoveredHistory.items.length, 2);
const recoveredTitles = api.storedAnimeTitles(mentionsOnly, recoveredHistory);
assert.equal(
  api.rankedTitles(
    api.latestSnapshotTitles(recoveredTitles, api.latestSnapshotDate(mentionsOnly, recoveredHistory)),
    "popularity",
  )[0].title,
  "Attack on Titan",
);
assert.equal(api.titleMetricPoints(recoveredHistory, recoveredTitles[0], "popularity").length, 1);

const cachedMentions = {
  items: [
    snap(1, "Attack on Titan", "2026-12-25", "anilist_popularity", "1093793"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_trending", "40"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_popularity", "1027496"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_trending", "23"),
  ],
};
const freshHistory = {
  items: [
    snap(1, "Attack on Titan", "2026-12-25", "anilist_popularity", "1093793"),
    snap(1, "Attack on Titan", "2026-12-25", "anilist_trending", "40"),
    snap(1, "Attack on Titan", "2026-12-26", "anilist_popularity", "1094100"),
    snap(1, "Attack on Titan", "2026-12-26", "anilist_trending", "42"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_popularity", "1027496"),
    snap(2, "Demon Slayer", "2026-12-25", "anilist_trending", "23"),
    snap(2, "Demon Slayer", "2026-12-26", "anilist_popularity", "1027800"),
    snap(2, "Demon Slayer", "2026-12-26", "anilist_trending", "25"),
  ],
};
const mixedTitles = api.storedAnimeTitles(cachedMentions, freshHistory);
const mixedDate = api.latestSnapshotDate(cachedMentions, freshHistory);
assert.equal(mixedDate, "2026-12-26");
assert.deepEqual(
  api.rankedTitles(api.latestSnapshotTitles(mixedTitles, mixedDate), "popularity").map(
    (item) => [item.title, item.popularity, item.snapshotDate],
  ),
  [
    ["Attack on Titan", "1094100", "2026-12-26"],
    ["Demon Slayer", "1027800", "2026-12-26"],
  ],
);

console.log("ranking page helpers ok");

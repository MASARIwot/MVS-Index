const assert = require("node:assert/strict");
const api = require("../../src/mvs_index/site/public/calendar-week.js");

assert.equal(api.mondayOf("2026-12-23"), "2026-12-21");
assert.equal(api.mondayOf("2026-12-21"), "2026-12-21");
assert.equal(api.mondayOf("2026-12-27"), "2026-12-21");
assert.deepEqual(api.weekDays("2026-12-23"), [
  "2026-12-21",
  "2026-12-22",
  "2026-12-23",
  "2026-12-24",
  "2026-12-25",
  "2026-12-26",
  "2026-12-27",
]);
assert.equal(api.weekdayLabelUk("2026-12-21"), "Понеділок");
assert.equal(api.weekdayLabelUk("2026-12-24"), "Четвер");
assert.equal(api.weekdayLabelUk("2026-12-27"), "Неділя");
assert.equal(api.formatDayUk("2026-12-24"), "24 грудня");
assert.equal(api.formatWeekRangeUk("2026-12-21"), "21–27 грудня 2026");
assert.equal(api.formatWeekRangeUk("2026-12-28"), "28 грудня 2026 – 3 січня 2027");
assert.equal(api.selectedWeekMonday("", "2026-12-26"), "2026-12-21");
assert.equal(api.selectedWeekMonday("2026-12-30", "2026-12-26"), "2026-12-28");

const items = [
  { event_date: "2026-12-23", kind: "premiere", title_en: "Kept premiere" },
  { event_date: "2026-12-24", kind: "season_finale", title_en: "Kept finale" },
  { event_date: "2026-12-20", kind: "premiere", title_en: "Previous week" },
  { event_date: "2026-12-28", kind: "premiere", title_en: "Next week" },
  { event_date: "not-a-date", kind: "premiere", title_en: "Invented" },
];
assert.deepEqual(
  api.eventsInWeek(items, "2026-12-21").map((item) => item.title_en),
  ["Kept premiere", "Kept finale"],
);
assert.deepEqual(
  api.filterByKind(api.eventsInWeek(items, "2026-12-21"), "premiere").map((item) => item.title_en),
  ["Kept premiere"],
);
const grouped = api.groupByDay(api.eventsInWeek(items, "2026-12-21"), api.weekDays("2026-12-21"));
assert.equal(grouped["2026-12-22"].length, 0);
assert.equal(grouped["2026-12-23"].length, 1);
assert.equal(Object.keys(grouped).length, 7);
assert.deepEqual(
  api.pastEvents(
    [
      { event_date: "2026-12-25", kind: "premiere" },
      { event_date: "2026-12-26", kind: "season_finale" },
      { event_date: "2026-12-27", kind: "premiere" },
    ],
    "2026-12-26",
  ).map((item) => item.event_date),
  ["2026-12-25"],
);
assert.deepEqual(api.filterKindsToShow(items), ["premiere", "season_finale"]);
assert.deepEqual(
  api.filterKindsToShow([...items, { event_date: "2026-12-23", kind: "game_release" }]),
  ["premiere", "season_finale", "game_release"],
);

console.log("calendar week helpers ok");

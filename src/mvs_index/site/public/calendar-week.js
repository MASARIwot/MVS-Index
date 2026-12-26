/* Week grouping for stored calendar dates. Does not invent events or clock times. */
(function (root) {
  const WEEKDAY_LABELS_UK = [
    "Понеділок",
    "Вівторок",
    "Середа",
    "Четвер",
    "П’ятниця",
    "Субота",
    "Неділя",
  ];
  const MONTHS_GENITIVE_UK = [
    "січня",
    "лютого",
    "березня",
    "квітня",
    "травня",
    "червня",
    "липня",
    "серпня",
    "вересня",
    "жовтня",
    "листопада",
    "грудня",
  ];
  const STORED_KINDS = [
    "premiere",
    "season_finale",
    "studio_announcement",
    "game_release",
  ];
  const DAY_KEY = /^(\d{4})-(\d{2})-(\d{2})$/;

  function parseDayKey(value) {
    const match = DAY_KEY.exec(String(value || ""));
    if (!match) {
      return null;
    }
    return {
      year: Number(match[1]),
      month: Number(match[2]),
      day: Number(match[3]),
      key: match[0],
    };
  }

  function shiftDayKey(dayKey, delta) {
    const parsed = new Date(`${dayKey}T12:00:00Z`);
    if (Number.isNaN(parsed.getTime())) {
      return "";
    }
    parsed.setUTCDate(parsed.getUTCDate() + delta);
    return parsed.toISOString().slice(0, 10);
  }

  function weekdayMonday0(dayKey) {
    const parsed = parseDayKey(dayKey);
    if (!parsed) {
      return -1;
    }
    const utcDay = new Date(`${parsed.key}T12:00:00Z`).getUTCDay();
    return (utcDay + 6) % 7;
  }

  function mondayOf(dayKey) {
    const index = weekdayMonday0(dayKey);
    if (index < 0) {
      return "";
    }
    return shiftDayKey(dayKey, -index);
  }

  function weekDays(monday) {
    const start = mondayOf(monday);
    if (!start) {
      return [];
    }
    return Array.from({ length: 7 }, (_, offset) => shiftDayKey(start, offset));
  }

  function weekdayLabelUk(dayKey) {
    const index = weekdayMonday0(dayKey);
    return index < 0 ? "" : WEEKDAY_LABELS_UK[index];
  }

  function formatDayUk(dayKey) {
    const parsed = parseDayKey(dayKey);
    if (!parsed) {
      return String(dayKey || "");
    }
    return `${parsed.day} ${MONTHS_GENITIVE_UK[parsed.month - 1]}`;
  }

  function formatWeekRangeUk(monday) {
    const days = weekDays(monday);
    if (days.length !== 7) {
      return "";
    }
    const start = parseDayKey(days[0]);
    const end = parseDayKey(days[6]);
    if (!start || !end) {
      return "";
    }
    if (start.year === end.year && start.month === end.month) {
      return `${start.day}–${end.day} ${MONTHS_GENITIVE_UK[start.month - 1]} ${start.year}`;
    }
    if (start.year === end.year) {
      return `${start.day} ${MONTHS_GENITIVE_UK[start.month - 1]} – ${end.day} ${MONTHS_GENITIVE_UK[end.month - 1]} ${start.year}`;
    }
    return `${start.day} ${MONTHS_GENITIVE_UK[start.month - 1]} ${start.year} – ${end.day} ${MONTHS_GENITIVE_UK[end.month - 1]} ${end.year}`;
  }

  function isStoredKind(kind) {
    return STORED_KINDS.includes(kind);
  }

  function storedEvents(items) {
    return (items || []).filter((item) => item && parseDayKey(item.event_date));
  }

  function eventsInWeek(items, monday) {
    const days = new Set(weekDays(monday));
    return storedEvents(items).filter((item) => days.has(item.event_date));
  }

  function filterByKind(items, kind) {
    const rows = storedEvents(items);
    if (!kind || kind === "all" || !isStoredKind(kind)) {
      return rows;
    }
    return rows.filter((item) => item.kind === kind);
  }

  function groupByDay(items, days) {
    const grouped = {};
    for (const day of days || []) {
      grouped[day] = [];
    }
    for (const item of storedEvents(items)) {
      if (grouped[item.event_date]) {
        grouped[item.event_date].push(item);
      }
    }
    return grouped;
  }

  function pastEvents(items, today) {
    if (!parseDayKey(today)) {
      return [];
    }
    return storedEvents(items).filter((item) => item.event_date < today);
  }

  function filterKindsToShow(items) {
    const present = new Set(storedEvents(items).map((item) => item.kind));
    return STORED_KINDS.filter(
      (kind) =>
        kind === "premiere" ||
        kind === "season_finale" ||
        present.has(kind),
    );
  }

  function selectedWeekMonday(weekParam, today) {
    const requested = mondayOf(weekParam);
    if (requested) {
      return requested;
    }
    return mondayOf(today);
  }

  const api = {
    WEEKDAY_LABELS_UK,
    STORED_KINDS,
    parseDayKey,
    shiftDayKey,
    mondayOf,
    weekDays,
    weekdayLabelUk,
    formatDayUk,
    formatWeekRangeUk,
    isStoredKind,
    storedEvents,
    eventsInWeek,
    filterByKind,
    groupByDay,
    pastEvents,
    filterKindsToShow,
    selectedWeekMonday,
  };

  root.MvsCalendarWeek = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

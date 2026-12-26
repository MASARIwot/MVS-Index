/* Title page facts from GET /api/v1/titles/{id}. Does not collect or invent history. */
(function (root) {
  const POPULARITY = "anilist_popularity";
  const TRENDING = "anilist_trending";
  const STEAM = "steam";

  function metricSource(metric) {
    if (metric === "steam") {
      return STEAM;
    }
    return metric === "popularity" ? POPULARITY : TRENDING;
  }

  function metricLabel(metric) {
    if (metric === "steam") {
      return "Гравці Steam";
    }
    return metric === "popularity" ? "Популярність" : "У тренді";
  }

  function titleHasAnilistHistory(history) {
    return (
      titleMetricPoints(history, "popularity").length > 0 ||
      titleMetricPoints(history, "trending").length > 0
    );
  }

  function titleChartMetric(history, metric) {
    if (titleHasAnilistHistory(history)) {
      return metric === "trending" ? "trending" : "popularity";
    }
    if (titleMetricPoints(history, "steam").length > 0) {
      return "steam";
    }
    return metric === "trending" ? "trending" : "popularity";
  }

  function shiftDayKey(dayKey, delta) {
    const parsed = new Date(`${dayKey}T12:00:00Z`);
    parsed.setUTCDate(parsed.getUTCDate() + delta);
    return parsed.toISOString().slice(0, 10);
  }

  function daysBetween(left, right) {
    const start = Date.parse(`${left}T12:00:00Z`);
    const end = Date.parse(`${right}T12:00:00Z`);
    if (!Number.isFinite(start) || !Number.isFinite(end)) {
      return null;
    }
    return Math.round((end - start) / 86400000);
  }

  function numericValue(raw) {
    if (raw === null || raw === undefined || raw === "") {
      return null;
    }
    const value = Number(raw);
    return Number.isFinite(value) ? value : null;
  }

  function titleMetricPoints(history, metric) {
    const source = metricSource(metric);
    const byDay = new Map();
    for (const item of history || []) {
      if (!item || item.source !== source || !item.snapshot_date) {
        continue;
      }
      const value = numericValue(item.value);
      if (value === null) {
        continue;
      }
      byDay.set(item.snapshot_date, {
        snapshot_date: item.snapshot_date,
        session_date: item.snapshot_date,
        value,
      });
    }
    return [...byDay.values()].sort((left, right) =>
      left.snapshot_date.localeCompare(right.snapshot_date),
    );
  }

  function titleChartSeries(history, metric) {
    const points = titleMetricPoints(history, metric);
    if (points.length < 2) {
      return points.map((item) => ({
        session_date: item.session_date,
        value: item.value,
      }));
    }
    const filled = [];
    let cursor = points[0].snapshot_date;
    const last = points[points.length - 1].snapshot_date;
    const byDay = new Map(points.map((item) => [item.snapshot_date, item]));
    while (cursor <= last) {
      const stored = byDay.get(cursor);
      filled.push({
        session_date: cursor,
        value: stored ? stored.value : null,
      });
      cursor = shiftDayKey(cursor, 1);
    }
    return filled;
  }

  function titleChartReady(history, metric) {
    return titleMetricPoints(history, metric).length >= 2;
  }

  function ukrainianDayWord(count) {
    const mod100 = count % 100;
    const mod10 = count % 10;
    if (mod100 >= 11 && mod100 <= 14) {
      return "днів";
    }
    if (mod10 === 1) {
      return "день";
    }
    if (mod10 >= 2 && mod10 <= 4) {
      return "дні";
    }
    return "днів";
  }

  function titleHistoryCopy(history, metric) {
    const dayCount = titleMetricPoints(history, metric).length;
    if (dayCount <= 0) {
      return "Збереженої історії ще немає.";
    }
    if (dayCount === 1) {
      return "Збережено 1 день. Лінію зміни ще не можна намалювати.";
    }
    if (dayCount < 7) {
      return `Збережено ${dayCount} ${ukrainianDayWord(dayCount)}. Точок для лінії ще мало.`;
    }
    return `Збережено ${dayCount} ${ukrainianDayWord(dayCount)} знімків.`;
  }

  function titleScaleNote(metric) {
    if (metric === "popularity") {
      return "Шкала популярності в межах збережених значень цього тайтла і не від нуля.";
    }
    return "";
  }

  function titleSnapshotCaption(metric) {
    if (metric === "steam") {
      return "Збережені знімки Steam.";
    }
    return "Збережені знімки AniList, не весь каталог.";
  }

  function titleEmptyFeedCopy() {
    return "Збережених подій для цього тайтла ще немає.";
  }

  function storedNumbers(points) {
    return points.map((item) => item.value).filter((value) => Number.isFinite(value));
  }

  function paddedRange(min, max) {
    if (min === max) {
      const pad = Math.max(Math.abs(min) * 0.002, 1);
      return [min - pad, max + pad];
    }
    const pad = (max - min) * 0.12;
    return [min - pad, max + pad];
  }

  function aboveZeroRange(min, max) {
    const padded = paddedRange(min, max);
    if (min <= 0) {
      return padded;
    }
    let low = padded[0];
    if (low <= 0) {
      low = Math.max(min / 2, Number.MIN_VALUE);
    }
    if (low >= min) {
      low = min > 1 ? min - 1 : min / 2;
    }
    return [low, padded[1]];
  }

  function titleYRange(metric, points) {
    const values = storedNumbers(points);
    if (!values.length) {
      return metric === "trending" ? [0, 1] : [1, 2];
    }
    const min = Math.min(...values);
    const max = Math.max(...values);
    if (metric === "trending") {
      const top = Math.max(max, 0);
      const padded = paddedRange(0, top);
      return [0, padded[1]];
    }
    return aboveZeroRange(min, max);
  }

  function appearanceItem(metric, point) {
    return {
      kind: "appearance",
      date: point.snapshot_date,
      sort: `${point.snapshot_date}T12:00:00.000Z`,
      metric,
      value: point.value,
    };
  }

  function changeItem(metric, previous, current) {
    return {
      kind: "change",
      date: current.snapshot_date,
      sort: `${current.snapshot_date}T12:00:00.000Z`,
      metric,
      from: previous.value,
      to: current.value,
    };
  }

  function snapshotFeedItems(history) {
    const items = [];
    const metrics = titleHasAnilistHistory(history)
      ? ["popularity", "trending"]
      : titleMetricPoints(history, "steam").length
        ? ["steam"]
        : ["popularity", "trending"];
    for (const metric of metrics) {
      const points = titleMetricPoints(history, metric);
      for (let index = 0; index < points.length; index += 1) {
        const current = points[index];
        const previous = index > 0 ? points[index - 1] : null;
        if (previous && daysBetween(previous.snapshot_date, current.snapshot_date) === 1) {
          items.push(changeItem(metric, previous, current));
        } else {
          items.push(appearanceItem(metric, current));
        }
      }
    }
    return items;
  }

  function calendarFeedItems(events) {
    return (events || [])
      .filter((item) => item && item.event_date)
      .map((item) => ({
        kind: "calendar",
        date: item.event_date,
        sort: `${item.event_date}T12:00:00.000Z`,
        event: item,
      }));
  }

  function headlineFeedItems(headlines) {
    return (headlines || [])
      .filter((item) => item && item.headline)
      .map((item) => ({
        kind: "headline",
        date: String(item.published_at || "").slice(0, 10),
        sort: item.published_at || "",
        headline: item,
      }));
  }

  function compareFeedItems(left, right) {
    const byTime = String(right.sort || "").localeCompare(String(left.sort || ""));
    if (byTime !== 0) {
      return byTime;
    }
    return String(left.kind).localeCompare(String(right.kind));
  }

  function titleFeedItems(payload) {
    const items = [
      ...snapshotFeedItems(payload && payload.history),
      ...calendarFeedItems(payload && payload.calendar),
      ...headlineFeedItems(payload && payload.headlines),
    ];
    items.sort(compareFeedItems);
    return items;
  }

  function titleShowsCompany(payload) {
    return Array.isArray(payload && payload.companies) && payload.companies.length > 0;
  }

  const api = {
    titleMetricPoints,
    titleChartSeries,
    titleChartReady,
    titleHistoryCopy,
    titleScaleNote,
    titleSnapshotCaption,
    titleEmptyFeedCopy,
    titleYRange,
    titleFeedItems,
    titleShowsCompany,
    titleHasAnilistHistory,
    titleChartMetric,
    metricLabel,
    daysBetween,
  };

  root.MvsTitlePage = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

/* Ranking facts from stored mention snapshots. Does not collect or invent history. */
(function (root) {
  const POPULARITY = "anilist_popularity";
  const TRENDING = "anilist_trending";
  const COMPARE_LIMIT = 5;
  const STORED_POSTER_PATH = /^\/posters\/(?:[1-9][0-9]*|(?:tmdb|tvmaze)-[1-9][0-9]*-(?:tv|movie|show)-[1-9][0-9]*-[1-9][0-9]*)\.(jpg|jpeg|png|webp)$/;

  function metricSource(metric) {
    return metric === "trending" ? TRENDING : POPULARITY;
  }

  function metricLabel(metric) {
    return metric === "trending" ? "У тренді" : "Популярність";
  }

  function rankingMetric(metric) {
    return metric === "trending" ? "trending" : "popularity";
  }

  function storedTitleId(value) {
    const number = Number(value);
    return Number.isInteger(number) && number > 0 ? number : null;
  }

  function isStoredPosterPath(value) {
    return typeof value === "string" && STORED_POSTER_PATH.test(value);
  }

  function numericValue(raw) {
    if (raw === null || raw === undefined || raw === "") {
      return null;
    }
    const value = Number(raw);
    return Number.isFinite(value) ? value : null;
  }

  function shiftDayKey(dayKey, delta) {
    const parsed = new Date(`${dayKey}T12:00:00Z`);
    parsed.setUTCDate(parsed.getUTCDate() + delta);
    return parsed.toISOString().slice(0, 10);
  }

  function isAnimeAnilistItem(item) {
    return Boolean(
      item &&
        item.kind === "anime" &&
        item.title &&
        (item.source === POPULARITY || item.source === TRENDING) &&
        item.snapshot_date,
    );
  }

  function rememberPoster(current, posterUrl) {
    if (!current.posterUrl && isStoredPosterPath(posterUrl)) {
      current.posterUrl = posterUrl;
    }
  }

  function emptyTitle(title, titleId) {
    return {
      title,
      titleId: titleId || null,
      posterUrl: "",
      snapshotDate: "",
      popularity: null,
      trending: null,
    };
  }

  function titleKey(titleId, title) {
    const stored = storedTitleId(titleId);
    return stored ? `id:${stored}` : `name:${title}`;
  }

  function applyMetric(current, source, value, snapshotDate) {
    if (!snapshotDate) {
      return;
    }
    if (current.snapshotDate && snapshotDate < current.snapshotDate) {
      return;
    }
    if (current.snapshotDate && snapshotDate > current.snapshotDate) {
      current.trending = null;
      current.popularity = null;
    }
    current.snapshotDate = snapshotDate;
    if (source === TRENDING) {
      current.trending = value;
    }
    if (source === POPULARITY) {
      current.popularity = value;
    }
  }

  function storedAnimeTitles(mentions, history) {
    const byKey = new Map();
    function remember(item) {
      const key = titleKey(item.title_id, item.title);
      const current = byKey.get(key) || emptyTitle(item.title, storedTitleId(item.title_id));
      const stored = storedTitleId(item.title_id);
      if (stored) {
        current.titleId = stored;
      }
      byKey.set(key, current);
      rememberPoster(current, item.poster_url);
      return current;
    }
    for (const item of (history && history.items) || []) {
      if (!isAnimeAnilistItem(item)) {
        continue;
      }
      const current = remember(item);
      applyMetric(current, item.source, item.value, item.snapshot_date);
    }
    for (const item of (mentions && mentions.items) || []) {
      if (!isAnimeAnilistItem(item)) {
        continue;
      }
      const current = remember(item);
      applyMetric(current, item.source, item.value, item.snapshot_date);
    }
    return [...byKey.values()];
  }

  function latestSnapshotDate(mentions, history) {
    let latest = "";
    for (const payload of [mentions, history]) {
      for (const item of (payload && payload.items) || []) {
        if (isAnimeAnilistItem(item) && item.snapshot_date > latest) {
          latest = item.snapshot_date;
        }
      }
    }
    return latest;
  }

  function latestSnapshotTitles(titles, snapshotDate) {
    if (!snapshotDate) {
      return [];
    }
    return (titles || []).filter((item) => item.snapshotDate === snapshotDate);
  }

  function rankedTitles(titles, metric) {
    const key = rankingMetric(metric);
    return (titles || [])
      .filter((item) => item[key] !== null && item[key] !== undefined && item[key] !== "")
      .slice()
      .sort((left, right) => {
        const delta = Number(right[key]) - Number(left[key]);
        if (delta !== 0) {
          return delta;
        }
        return left.title.localeCompare(right.title);
      });
  }

  function titleMetricPoints(history, title, metric) {
    const source = metricSource(metric);
    const titleId = storedTitleId(title && title.titleId);
    const byDay = new Map();
    for (const item of (history && history.items) || []) {
      if (!isAnimeAnilistItem(item) || item.source !== source) {
        continue;
      }
      const itemId = storedTitleId(item.title_id);
      const sameTitle = titleId && itemId ? itemId === titleId : Boolean(title) && item.title === title.title;
      if (!sameTitle) {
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

  function titleChartSeries(history, title, metric) {
    const points = titleMetricPoints(history, title, metric);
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

  function compareLineReady(history, titles, metric) {
    return (titles || []).some((item) => titleMetricPoints(history, item, metric).length >= 2);
  }

  function compareChartData(history, titles, metric) {
    const series = (titles || []).map((title) => {
      const points = titleMetricPoints(history, title, metric);
      return {
        title,
        points,
        line: points.length >= 2,
      };
    });
    const lineSeries = series.filter((item) => item.line);
    const days = new Set();
    for (const item of lineSeries) {
      for (const point of item.points) {
        days.add(point.snapshot_date);
      }
    }
    if (days.size === 0) {
      return {
        days: [],
        series: [],
        oneDay: series.filter((item) => item.points.length === 1),
        empty: series.filter((item) => item.points.length === 0),
      };
    }
    const orderedDays = [...days].sort();
    const first = orderedDays[0];
    const last = orderedDays[orderedDays.length - 1];
    const axis = [];
    let cursor = first;
    while (cursor <= last) {
      axis.push(cursor);
      cursor = shiftDayKey(cursor, 1);
    }
    return {
      days: axis,
      series: lineSeries.map((item) => {
        const byDay = new Map(item.points.map((point) => [point.snapshot_date, point.value]));
        return {
          title: item.title,
          values: axis.map((day) => (byDay.has(day) ? byDay.get(day) : null)),
        };
      }),
      oneDay: series.filter((item) => item.points.length === 1),
      empty: series.filter((item) => item.points.length === 0),
    };
  }

  function addCompareTitle(selected, title) {
    const next = Array.isArray(selected) ? selected.slice() : [];
    const titleId = storedTitleId(title && title.titleId);
    if (!title || next.length >= COMPARE_LIMIT) {
      return next;
    }
    const exists = next.some((item) => {
      const itemId = storedTitleId(item.titleId);
      if (titleId && itemId) {
        return itemId === titleId;
      }
      return item.title === title.title;
    });
    if (exists) {
      return next;
    }
    next.push(title);
    return next;
  }

  function removeCompareTitle(selected, title) {
    const titleId = storedTitleId(title && title.titleId);
    return (selected || []).filter((item) => {
      const itemId = storedTitleId(item.titleId);
      if (titleId && itemId) {
        return itemId !== titleId;
      }
      return item.title !== (title && title.title);
    });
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

  function historyCopy(dayCount, lineReady, truncated = false) {
    if (dayCount <= 0) {
      return "Знімків AniList ще немає.";
    }
    if (dayCount === 1 || !lineReady) {
      return dayCount === 1
        ? "Збережено 1 день. Лінію зміни ще не можна намалювати."
        : `Збережено ${dayCount} ${ukrainianDayWord(dayCount)}. Лінію зміни ще не можна намалювати.`;
    }
    if (dayCount < 7) {
      return `Збережено ${dayCount} ${ukrainianDayWord(dayCount)}. Точок для лінії ще мало.`;
    }
    if (truncated) return `Показано ${dayCount} ${ukrainianDayWord(dayCount)} знімків (історія обмежена 90 днями).`;
    return `Збережено ${dayCount} ${ukrainianDayWord(dayCount)} знімків.`;
  }

  function snapshotDayCount(history, mentions) {
    const days = new Set();
    for (const item of (history && history.items) || []) {
      if (isAnimeAnilistItem(item)) {
        days.add(item.snapshot_date);
      }
    }
    if (days.size === 0) {
      for (const item of (mentions && mentions.items) || []) {
        if (isAnimeAnilistItem(item)) {
          days.add(item.snapshot_date);
        }
      }
    }
    return days.size;
  }

  function rankingHistory(history, mentions) {
    if (((history && history.items) || []).some((item) => isAnimeAnilistItem(item))) {
      return history;
    }
    return {
      items: ((mentions && mentions.items) || []).filter((item) => isAnimeAnilistItem(item)),
    };
  }

  function rankCaption(count, snapshotDate, dateText) {
    const place = `Місце серед ${count} збережених тайтлів. Це не весь каталог AniList.`;
    return dateText ? `${place} Знімок ${dateText}.` : place;
  }

  function rankingIntro(metric) {
    if (metric === "trending") {
      return "Рейтинг за збереженим трендом AniList серед збережених тайтлів.";
    }
    return "Рейтинг за збереженою популярністю AniList серед збережених тайтлів.";
  }

  function emptyRankingCopy() {
    return "Знімків AniList ще немає.";
  }

  function emptyMetricCopy(metric) {
    return metric === "trending"
      ? "Для цього знімка збереженого тренду ще немає."
      : "Для цього знімка збереженої популярності ще немає.";
  }

  function emptyCompareCopy() {
    return "Оберіть до 5 збережених тайтлів, щоб порівняти збережені денні значення.";
  }

  function emptyCompareHistoryCopy() {
    return "Для обраних тайтлів збереженої історії цього показника ще немає.";
  }

  function oneDayCompareCopy(title, dateText, valueText, metric) {
    return `${title}: ${dateText} · ${metricLabel(metric)} · ${valueText}. Збережено 1 день. Лінію зміни ще не можна намалювати.`;
  }

  function compareLimitCopy() {
    return "Можна порівняти щонайбільше 5 збережених тайтлів.";
  }

  function missingDayCopy() {
    return "Лінія показує лише збережені дні. Пропущені дні не домальовуються.";
  }

  function storedNumbers(chartData) {
    const values = [];
    for (const series of (chartData && chartData.series) || []) {
      for (const value of series.values || []) {
        if (Number.isFinite(value)) {
          values.push(value);
        }
      }
    }
    return values;
  }

  function paddedRange(min, max) {
    if (min === max) {
      const pad = Math.max(Math.abs(min) * 0.002, 1);
      return [min - pad, max + pad];
    }
    const pad = (max - min) * 0.12;
    return [min - pad, max + pad];
  }

  function rankingYRange(metric, chartData) {
    const values = storedNumbers(chartData);
    if (!values.length) {
      return metric === "trending" ? [0, 1] : [1, 2];
    }
    const min = Math.min(...values);
    const max = Math.max(...values);
    if (metric === "trending") {
      const padded = paddedRange(0, Math.max(max, 0));
      return [0, padded[1]];
    }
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

  function rankingScaleNote(metric) {
    if (metric === "popularity") {
      return "Шкала популярності в межах збережених значень обраних тайтлів і не від нуля.";
    }
    return "";
  }

  function titlesWithMetricHistory(history, titles, metric) {
    return (titles || []).filter((item) => titleMetricPoints(history, item, metric).length > 0);
  }

  function compareCandidates(history, titles, selected, metric) {
    const chosen = new Set(
      (selected || []).map((item) => titleKey(item.titleId, item.title)),
    );
    return titlesWithMetricHistory(history, titles, metric)
      .filter((item) => !chosen.has(titleKey(item.titleId, item.title)))
      .slice()
      .sort((left, right) => left.title.localeCompare(right.title));
  }

  function titleMetricHasValue(title, metric) {
    const key = rankingMetric(metric);
    return title && title[key] !== null && title[key] !== undefined && title[key] !== "";
  }

  const api = {
    COMPARE_LIMIT,
    metricSource,
    metricLabel,
    rankingMetric,
    storedTitleId,
    isStoredPosterPath,
    storedAnimeTitles,
    latestSnapshotDate,
    latestSnapshotTitles,
    rankedTitles,
    titleMetricPoints,
    titleChartSeries,
    compareLineReady,
    compareChartData,
    addCompareTitle,
    removeCompareTitle,
    historyCopy,
    snapshotDayCount,
    rankingHistory,
    rankCaption,
    rankingIntro,
    emptyRankingCopy,
    emptyMetricCopy,
    emptyCompareCopy,
    emptyCompareHistoryCopy,
    oneDayCompareCopy,
    compareLimitCopy,
    missingDayCopy,
    rankingYRange,
    rankingScaleNote,
    compareCandidates,
    titlesWithMetricHistory,
    titleKey,
  };

  root.MvsRankingPage = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

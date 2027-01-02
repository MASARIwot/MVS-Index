/* Comparisons of stored AniList snapshots. Missing days remain missing. */
(function (root) {
  const DAY_MS = 86400000;
  const METRICS = Object.freeze({
    anilist_trending: Object.freeze({
      key: "anilist_trending",
      label: "Активність на AniList",
      unit: "пунктів активності",
      description: "Різниця між двома збереженими вимірюваннями активності за годину до збору даних.",
    }),
    anilist_popularity: Object.freeze({
      key: "anilist_popularity",
      label: "Користувачі AniList",
      unit: "користувачів",
      description: "Чиста зміна кількості користувачів, які додали тайтл до свого списку на AniList.",
    }),
  });

  function timestamp(day) {
    return Date.parse(`${day}T00:00:00Z`);
  }

  function validDay(day) {
    if (typeof day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return false;
    const time = timestamp(day);
    return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === day;
  }

  function shiftDay(day, delta) {
    return new Date(timestamp(day) + delta * DAY_MS).toISOString().slice(0, 10);
  }

  function dayDistance(start, end) {
    return Math.round((timestamp(end) - timestamp(start)) / DAY_MS);
  }

  function daysBetween(start, end) {
    const days = [];
    for (let day = start; day <= end; day = shiftDay(day, 1)) days.push(day);
    return days;
  }

  function storedValue(value) {
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (typeof value !== "string" || value.trim() === "") return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function metricOf(key) {
    if (!Object.prototype.hasOwnProperty.call(METRICS, key)) {
      throw new Error(`Unknown metric: ${key}`);
    }
    return METRICS[key];
  }

  class InterestHistory {
    constructor(snapshots) {
      this.titles = new Map();
      this.days = new Set();
      for (const snapshot of snapshots || []) {
        if (!snapshot || snapshot.kind !== "anime") continue;
        if (!Object.prototype.hasOwnProperty.call(METRICS, snapshot.source)) continue;
        const id = Number(snapshot.title_id);
        const value = storedValue(snapshot.value);
        if (!Number.isInteger(id) || id <= 0 || value === null || !validDay(snapshot.snapshot_date)) {
          continue;
        }
        let title = this.titles.get(id);
        if (!title) {
          title = {
            id,
            name: String(snapshot.title || `Тайтл ${id}`),
            posterUrl: "",
            series: new Map(Object.keys(METRICS).map((key) => [key, new Map()])),
          };
          this.titles.set(id, title);
        }
        if (!title.posterUrl && snapshot.poster_url) title.posterUrl = snapshot.poster_url;
        title.series.get(snapshot.source).set(snapshot.snapshot_date, value);
        this.days.add(snapshot.snapshot_date);
      }
      this.sortedDays = [...this.days].sort();
      for (const title of this.titles.values()) {
        for (const [metric, series] of title.series) {
          title.series.set(metric, new Map([...series].sort(([a], [b]) => a.localeCompare(b))));
        }
      }
    }

    get firstDay() {
      return this.sortedDays[0] || null;
    }

    get lastDay() {
      return this.sortedDays[this.sortedDays.length - 1] || null;
    }

    periods() {
      if (!this.lastDay) return [];
      const end = this.lastDay;
      const periods = [{ key: "day", label: "За день", start: shiftDay(end, -1), end }];
      if (dayDistance(this.firstDay, end) >= 7) {
        periods.push({ key: "week", label: "7 днів", start: shiftDay(end, -7), end });
      }
      periods.push({ key: "all", label: this.truncated ? "Останні 90 днів" : "Уся збережена історія", start: this.firstDay, end });
      return periods;
    }

    series(id, metric) {
      const title = this.titles.get(id);
      return title ? title.series.get(metric) || new Map() : new Map();
    }

    points(id, metric, start, end) {
      const series = this.series(id, metric);
      return daysBetween(start, end).map((day) => ({
        day,
        value: series.has(day) ? series.get(day) : null,
      }));
    }
  }

  function byMagnitude(a, b) {
    const difference = Math.abs(b.change) - Math.abs(a.change);
    if (difference) return difference;
    if (a.endValue !== b.endValue) return b.endValue - a.endValue;
    return a.title.id - b.title.id;
  }

  class InterestComparison {
    constructor(snapshots, metric, start, end) {
      metricOf(metric);
      if (!validDay(start) || !validDay(end) || start > end) {
        throw new Error("Invalid comparison dates");
      }
      this.history = snapshots instanceof InterestHistory ? snapshots : new InterestHistory(snapshots);
      this.metric = metric;
      this.start = start;
      this.end = end;
    }

    entry(id) {
      const title = this.history.titles.get(id);
      if (!title) return null;
      const series = this.history.series(id, this.metric);
      const startValue = series.has(this.start) ? series.get(this.start) : null;
      const endValue = series.has(this.end) ? series.get(this.end) : null;
      const stored = [...series]
        .filter(([day]) => day <= this.end)
        .map(([day, value]) => ({ day, value }));
      const comparable = this.start < this.end && startValue !== null && endValue !== null;
      const change = comparable ? endValue - startValue : null;
      const flagged = comparable
        && this.metric === "anilist_popularity"
        && startValue === 0
        && endValue > 0;

      let available = [];
      const before = stored.filter((point) => point.day < this.start);
      if (startValue === null && before.length) available.push(before[before.length - 1]);
      available = available.concat(stored.filter((point) => point.day >= this.start));

      return {
        title,
        metric: this.metric,
        start: this.start,
        end: this.end,
        startValue,
        endValue,
        comparable,
        flagged,
        change,
        percentage: comparable && startValue !== 0 ? (change / startValue) * 100 : null,
        stored,
        available,
        latest: stored.length ? stored[stored.length - 1] : null,
      };
    }

    calculate() {
      const comparable = [];
      const insufficient = [];
      const flagged = [];
      for (const id of this.history.titles.keys()) {
        const entry = this.entry(id);
        if (!entry.comparable) insufficient.push(entry);
        else if (entry.flagged) flagged.push(entry);
        else comparable.push(entry);
      }
      insufficient.sort((a, b) => {
        const aDay = a.latest ? a.latest.day : "";
        const bDay = b.latest ? b.latest.day : "";
        return bDay.localeCompare(aDay) || a.title.id - b.title.id;
      });
      const growth = comparable.filter((entry) => entry.change > 0).sort(byMagnitude);
      const decline = comparable.filter((entry) => entry.change < 0).sort(byMagnitude);
      return {
        metric: this.metric,
        start: this.start,
        end: this.end,
        comparable,
        insufficient,
        flagged: flagged.sort(byMagnitude),
        growth,
        decline,
        unchanged: comparable.filter((entry) => entry.change === 0),
        comparableCount: comparable.length + flagged.length,
        total: this.history.titles.size,
        startMissing: ![...this.history.titles.keys()].some(
          (id) => this.history.series(id, this.metric).has(this.start),
        ),
      };
    }
  }

  const api = {
    METRICS,
    InterestHistory,
    InterestComparison,
    timestamp,
    shiftDay,
    dayDistance,
    daysBetween,
    metricOf,
  };
  root.MvsInterestModel = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

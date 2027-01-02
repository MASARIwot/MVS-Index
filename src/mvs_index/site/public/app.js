const BASE = location.pathname === "/demo" || location.pathname.startsWith("/demo/")
  ? "/demo"
  : "";
const OSLO = "Europe/Oslo";
const TITLE_NEWS_PREVIEW = 5;
const HOME_RANK_PREVIEW = 6;
const HOME_MELODIC_PREVIEW = 1;
const HOME_MOBILE_PREVIEW = 3;
const MELODIC_EMPTY = "Опублікованих новин MelodicVoice ще немає.";
const MELODIC_UNAVAILABLE = "Не вдалося отримати новини MelodicVoice.";
const UK_MONTHS_GENITIVE = [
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
const HOME_CALENDAR_PREVIEW = 5;
const NEWS_TABS = ["melodicvoice", "anime", "headlines", "popularity"];
const TREND_PREVIEW = 5;
const TITLE_TREND_PREVIEW = 10;
const STORED_POSTER_PATH = /^\/posters\/(?:[1-9][0-9]*|(?:tmdb|tvmaze)-[1-9][0-9]*-(?:tv|movie|show)-[1-9][0-9]*-[1-9][0-9]*)\.(jpg|jpeg|png|webp)$/;

const cache = new Map();
const state = {
  chart: null,
  chartItems: [],
  chartKey: "value",
  newsTab: "melodicvoice",
  routeName: "today",
  homeMetric: "popularity",
  homeNewsLanguage: "uk",
  popularityMetric: "popularity",
  popularityMode: "bars",
  popularityTitle: "",
  titleMetric: "popularity",
  rankingMetric: "popularity",
  rankingMode: "bars",
  rankingCompare: [],
  rankingChartData: null,
  chartOptions: {},
  marketHistory: null,
};

function sitePath(path) {
  if (!path || path === "/") {
    return `${BASE}/`;
  }
  return `${BASE}${path}`;
}

function companyPath(symbol) {
  return sitePath(`/companies/${encodeURIComponent(symbol)}`);
}

function storedTitleId(value) {
  const number = Number(value);
  return Number.isInteger(number) && number > 0 ? number : null;
}

function titlePath(titleId) {
  return sitePath(`/titles/${titleId}`);
}

function melodicVoicePath(storyId) {
  return sitePath(`/melodicvoice/${storyId}`);
}

function newsPath(tab = "melodicvoice") {
  const path = sitePath("/news");
  if (!tab || tab === "melodicvoice" || !NEWS_TABS.includes(tab)) {
    return path;
  }
  return `${path}?tab=${encodeURIComponent(tab)}`;
}

function calendarWeekApi() {
  return window.MvsCalendarWeek || null;
}

function calendarPath({ week, kind } = {}) {
  const path = sitePath("/calendar");
  const params = new URLSearchParams();
  if (week) {
    params.set("week", week);
  }
  if (kind && kind !== "all") {
    params.set("kind", kind);
  }
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}

function newsLink(tab, text) {
  const node = link(newsPath(tab), text);
  node.dataset.newsTab = tab;
  return node;
}

function applyNewsTabFromLocation() {
  const tab = new URLSearchParams(location.search).get("tab");
  state.newsTab = tab && NEWS_TABS.includes(tab) ? tab : "melodicvoice";
}

function formatNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return number.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

function formatSessionDate(value) {
  if (!value) {
    return "";
  }
  const parsed = new Date(`${value}T12:00:00Z`);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

function osloDate(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: OSLO,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

function osloDayKey(value) {
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return "";
  }
  return osloDate(parsed);
}

function shiftDayKey(dayKey, delta) {
  const parsed = new Date(`${dayKey}T12:00:00Z`);
  parsed.setUTCDate(parsed.getUTCDate() + delta);
  return parsed.toISOString().slice(0, 10);
}

function formatUkrainianDay(dayKey, { withYear = false } = {}) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dayKey || ""));
  if (!match) {
    return String(dayKey || "");
  }
  const year = Number(match[1]);
  const month = UK_MONTHS_GENITIVE[Number(match[2]) - 1];
  const day = Number(match[3]);
  const currentYear = Number(osloDate().slice(0, 4));
  const yearText = withYear || year !== currentYear ? ` ${year}` : "";
  return `${day} ${month}${yearText}`;
}

function newsDayLabel(dayKey) {
  const today = osloDate();
  if (dayKey === today) {
    return "Сьогодні";
  }
  if (dayKey === shiftDayKey(today, -1)) {
    return "Учора";
  }
  return formatUkrainianDay(dayKey);
}

function formatOsloClock(value) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return "";
  }
  return parsed.toLocaleTimeString("uk-UA", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: OSLO,
  });
}

function formatOsloTime(value) {
  if (!value) {
    return "";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  const dayKey = osloDayKey(parsed);
  const clock = formatOsloClock(parsed);
  return `${formatUkrainianDay(dayKey, { withYear: true })}, ${clock} Осло`;
}

function formatTitleCount(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value === null || value === undefined ? "" : String(value);
  }
  return number.toLocaleString("uk-UA", { maximumFractionDigits: 0 });
}

function decodeHtml(value) {
  const text = String(value || "");
  if (!text.includes("&")) {
    return text;
  }
  const area = document.createElement("textarea");
  area.innerHTML = text;
  return area.value;
}

function formatChange(value) {
  if (value === null || value === undefined || value === "") {
    return "n/a";
  }
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  const percent = number * 100;
  const sign = percent > 0 ? "+" : "";
  return `${sign}${percent.toLocaleString("en-US", { maximumFractionDigits: 2 })}%`;
}

function changeClass(value) {
  const number = Number(value);
  if (!Number.isFinite(number) || number === 0) {
    return "";
  }
  return number > 0 ? "up" : "down";
}

function sentimentClass(score) {
  if (score === null || score === undefined || score === "") {
    return "sentiment-neu";
  }
  const number = Number(score);
  if (!Number.isFinite(number) || number === 0) {
    return "sentiment-neu";
  }
  return number > 0 ? "sentiment-pos" : "sentiment-neg";
}

function sentimentLabel(score) {
  if (score === null || score === undefined || score === "") {
    return "sentiment n/a";
  }
  return `sentiment ${formatNumber(score)}`;
}

function sentimentLabelUk(score) {
  if (score === null || score === undefined || score === "") {
    return "настрій невідомий";
  }
  const number = Number(score);
  if (!Number.isFinite(number)) {
    return "настрій невідомий";
  }
  if (number > 0.05) {
    return "позитивний";
  }
  if (number < -0.05) {
    return "негативний";
  }
  return "нейтральний";
}

function sentimentClassUk(score) {
  const label = sentimentLabelUk(score);
  if (label === "позитивний") {
    return "sentiment-pos";
  }
  if (label === "негативний") {
    return "sentiment-neg";
  }
  return "sentiment-neu";
}

function directionLabel(direction) {
  if (direction === "up") {
    return "вгору";
  }
  if (direction === "down") {
    return "вниз";
  }
  if (direction === "flat") {
    return "рівно";
  }
  return direction || "n/a";
}

function directionClass(direction) {
  if (direction === "up") {
    return "up";
  }
  if (direction === "down") {
    return "down";
  }
  return "";
}

function isHttpUrl(value) {
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch (_error) {
    return false;
  }
}

function mentionLabel(source) {
  if (source === "anilist_trending") {
    return "У тренді";
  }
  if (source === "anilist_popularity") {
    return "Популярність";
  }
  if (source === "steam") {
    return "Гравці Steam";
  }
  return source;
}

function metricSource(metric) {
  return metric === "popularity" ? "anilist_popularity" : "anilist_trending";
}

function metricLabel(metric) {
  return metric === "popularity" ? "Популярність" : "У тренді";
}

function calendarKindLabel(item) {
  return item.kind_label || item.kind || "";
}

function calendarKindLabelUk(item) {
  if (item.kind === "premiere") {
    return "Прем’єра";
  }
  if (item.kind === "season_finale") {
    return "Фінал сезону";
  }
  if (item.kind === "studio_announcement") {
    return "Анонс студії";
  }
  if (item.kind === "game_release") {
    return "Реліз гри";
  }
  return calendarKindLabel(item);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

function link(href, text, className) {
  const node = el("a", className, text);
  node.href = href;
  node.dataset.link = "";
  return node;
}

function card(title) {
  const section = el("section", "card");
  if (title) {
    section.append(el("h2", "", title));
  }
  return section;
}

function board(extraClass) {
  const wrap = el("div", extraClass ? `board ${extraClass}` : "board");
  const left = el("div", "board-col board-left");
  const center = el("div", "board-col board-center");
  const right = el("div", "board-col board-right");
  wrap.append(left, center, right);
  return { wrap, left, center, right };
}

function isWideScreen() {
  return window.matchMedia("(min-width: 1101px)").matches;
}

async function readJson(path, { allow404 = false } = {}) {
  if (cache.has(path)) {
    return cache.get(path);
  }
  const response = await fetch(path);
  if (allow404 && response.status === 404) {
    cache.set(path, null);
    return null;
  }
  if (!response.ok) {
    throw new Error("unavailable");
  }
  const payload = await response.json();
  cache.set(path, payload);
  return payload;
}

function homePath() {
  return BASE || "/";
}

function parseRoute(pathname) {
  const clean = pathname.replace(/\/+$/, "") || "/";
  if (clean === homePath() || (BASE && clean === BASE)) {
    return { name: "today", nav: "today" };
  }
  if (clean === `${BASE}/ranking`) {
    return { name: "ranking", nav: "ranking" };
  }
  if (clean === `${BASE}/interest`) {
    return { name: "interest", nav: "today" };
  }
  if (!BASE && clean === "/popularity" && window.MvsPopularity) {
    return { name: "popularity", nav: "popularity" };
  }
  if (clean === `${BASE}/prices`) {
    return { name: "prices", nav: "prices" };
  }
  if (clean === `${BASE}/news`) {
    return { name: "news", nav: "news" };
  }
  if (clean === `${BASE}/calendar`) {
    return { name: "calendar", nav: "calendar" };
  }
  if (!BASE && clean === "/calendar/episodes" && window.MvsEpisodeSchedule) {
    return { name: "episodes", nav: "calendar" };
  }
  if (clean === `${BASE}/favorites`) {
    return { name: "favorites", nav: "favorites" };
  }
  const company = BASE
    ? clean.match(new RegExp(`^${BASE}/companies/([^/]+)$`))
    : clean.match(/^\/companies\/([^/]+)$/);
  if (company) {
    return {
      name: "company",
      nav: "prices",
      symbol: decodeURIComponent(company[1]),
    };
  }
  const title = BASE
    ? clean.match(new RegExp(`^${BASE}/titles/([1-9][0-9]*)$`))
    : clean.match(/^\/titles\/([1-9][0-9]*)$/);
  if (title) {
    return {
      name: "title",
      nav: "today",
      titleId: Number(title[1]),
    };
  }
  const studio = clean.match(new RegExp(`^${BASE}/studios/([1-9][0-9]*)$`));
  if (studio) {
    return {
      name: "studio",
      nav: "today",
      studioId: Number(studio[1]),
    };
  }
  const story = BASE
    ? clean.match(new RegExp(`^${BASE}/melodicvoice/([1-9][0-9]*)$`))
    : clean.match(/^\/melodicvoice\/([1-9][0-9]*)$/);
  if (story) {
    return {
      name: "melodicvoice",
      nav: "news",
      storyId: Number(story[1]),
    };
  }
  return { name: "missing", nav: "today" };
}

function markNav(navName) {
  for (const item of document.querySelectorAll("[data-nav]")) {
    item.classList.toggle("active", item.dataset.nav === navName);
  }
}

function setUpdated(status) {
  const updated = document.getElementById("updated");
  if (status && status.worker_last_seen) {
    updated.textContent = `Оновлено ${formatOsloTime(status.worker_last_seen)}`;
    return;
  }
  updated.textContent = "Час оновлення ще невідомий.";
}

function destroyChart() {
  if (state.chart) {
    state.chart.destroy();
    state.chart = null;
  }
}

function chartWidth(host) {
  const measured = Math.floor(host.getBoundingClientRect().width || host.clientWidth || 0);
  return Math.max(measured, 1);
}

function rangeCrossesYears(items) {
  const years = new Set(
    (items || [])
      .map((item) => String(item.session_date || "").slice(0, 4))
      .filter((year) => year.length === 4),
  );
  return years.size > 1;
}

function dateSplits(u) {
  const data = u.data[0] || [];
  if (data.length === 0) {
    return [];
  }
  const slots = chartWidth(u.root) < 480 ? 3 : 6;
  if (data.length <= Math.max(slots, 4)) {
    return [...new Set(data)];
  }
  const lastIndex = data.length - 1;
  const splits = [];
  for (let i = 0; i < slots; i += 1) {
    const index = Math.round((i * lastIndex) / Math.max(slots - 1, 1));
    const stamp = data[index];
    if (!splits.includes(stamp)) {
      splits.push(stamp);
    }
  }
  return splits;
}

function seriesFrom(items, valueKey) {
  const xs = [];
  const ys = [];
  for (const item of items || []) {
    const stamp = Date.parse(`${item.session_date}T00:00:00Z`) / 1000;
    const raw = item[valueKey];
    if (!Number.isFinite(stamp)) {
      continue;
    }
    if (raw === null || raw === undefined || raw === "") {
      xs.push(stamp);
      ys.push(null);
      continue;
    }
    const value = Number(raw);
    if (!Number.isFinite(value)) {
      continue;
    }
    xs.push(stamp);
    ys.push(value);
  }
  return [xs, ys];
}

function marketDateSplits(u) {
  const data = u.data[0] || [];
  if (!data.length) return [];
  const width = chartWidth(u.root);
  const slots = width < 420 ? 3 : width < 700 ? 4 : width < 1000 ? 5 : 7;
  if (data.length <= slots) return [...new Set(data)];
  const first = data[0];
  const last = data[data.length - 1];
  const splits = [];
  for (let i = 0; i < slots; i += 1) {
    const target = first + ((last - first) * i) / (slots - 1);
    let nearest = data[0];
    for (const stamp of data) {
      if (Math.abs(stamp - target) < Math.abs(nearest - target)) nearest = stamp;
    }
    if (!splits.includes(nearest)) splits.push(nearest);
  }
  return splits;
}

function marketYRange(_u, min, max) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  const span = max - min;
  const padding = span > 0 ? span * 0.08 : Math.max(Math.abs(max) * 0.05, 1);
  return [min - padding, max + padding];
}

function drawChart(
  host,
  items,
  valueKey,
  {
    ukrainianDates = false,
    countValues = false,
    yRange = null,
    showPoints = false,
    market = null,
  } = {},
) {
  destroyChart();
  host.replaceChildren();
  state.chartItems = items || [];
  state.chartKey = valueKey;
  state.chartOptions = { ukrainianDates, countValues, yRange, showPoints, market };
  if (!window.uPlot || !items || items.length === 0) {
    return null;
  }
  const data = seriesFrom(items, valueKey);
  if (data[0].length === 0) {
    return null;
  }
  const includeYear = rangeCrossesYears(items);
  const width = chartWidth(host);
  const height = market
    ? width < 480
      ? 300
      : width < 800
        ? 360
        : 420
    : host.classList.contains("compact")
      ? 160
      : host.classList.contains("title-history-chart")
        ? 280
        : 240;
  const scales = {
    x: {
      time: true,
      range: (_u, min, max) => [min, max],
      ...(market && data[0].length === 1
        ? { min: data[0][0] - 86400, max: data[0][0] + 86400 }
        : {}),
    },
  };
  if (typeof yRange === "function") {
    scales.y = { range: yRange };
  } else if (market) {
    scales.y = { range: marketYRange };
  }
  const axisFont = '13px "Scada", sans-serif';
  state.chart = new uPlot(
    {
      width,
      height,
      padding: market ? [12, width < 480 ? 44 : 62, 8, 4] : [12, 40, 8, 4],
      legend: { show: false },
      cursor: market
        ? { show: false, drag: { x: false, y: false } }
        : { drag: { x: false, y: false } },
      spanGaps: false,
      scales,
      axes: [
        {
          stroke: "#6b6b6b",
          grid: { stroke: "#eeeeee" },
          splits: market ? marketDateSplits : dateSplits,
          values: (_u, ticks) =>
            ticks.map((tick) => {
              const dayKey = new Date(tick * 1000).toISOString().slice(0, 10);
              if (market) {
                const parts = window.MvsMarketHistory.date(dayKey).split(" ");
                return `${parts[0]} ${parts[1]}\n${parts[2]}`;
              }
              if (ukrainianDates) {
                return formatUkrainianDay(dayKey, { withYear: includeYear });
              }
              return new Date(tick * 1000).toLocaleDateString("en-GB", {
                day: "numeric",
                month: "short",
                year: includeYear ? "numeric" : undefined,
                timeZone: "UTC",
              });
            }),
          alignTo: 1,
          ...(market ? { font: axisFont, size: 46 } : {}),
        },
        {
          stroke: "#6b6b6b",
          grid: { stroke: "#eeeeee" },
          size: market ? (width < 480 ? 62 : 76) : countValues ? 78 : 50,
          values: market
            ? (_u, ticks) => ticks.map((tick) => window.MvsMarketHistory.plainNumber(tick))
            : countValues
              ? (_u, ticks) => ticks.map((tick) => formatTitleCount(tick))
              : undefined,
          ...(market ? { font: axisFont } : {}),
        },
      ],
      series: [
        {},
        {
          stroke: "#222262",
          width: 2,
          fill: "rgba(34,34,98,0.08)",
          ...(showPoints || (market && items.length <= 35)
            ? { points: { show: true, size: market ? 5 : 7 } }
            : {}),
        },
      ],
      ...(market ? { hooks: { draw: [(u) => market.paintSelection(u)] } } : {}),
    },
    data,
    host,
  );
  return state.chart;
}

function demoDisclaimerUk(disclaimer) {
  if (!disclaimer || disclaimer === "Demo, not a buy signal.") {
    return "Демо, це не сигнал купувати.";
  }
  return disclaimer;
}

function demoHistoryNoteUk(note) {
  if (note === "Data is still short.") {
    return "Даних ще мало.";
  }
  if (note === "Data is still short. Demo computed from price only.") {
    return "Даних ще мало. Демо пораховане лише з ціни.";
  }
  return note;
}

function headlineNode(item) {
  const text = decodeHtml(item.headline);
  if (isHttpUrl(item.url)) {
    const headline = el("a", "headline", text);
    headline.href = item.url;
    headline.rel = "noopener noreferrer";
    headline.target = "_blank";
    headline.lang = "en";
    return headline;
  }
  const headline = el("div", "headline", text);
  headline.lang = "en";
  return headline;
}

function appendHeadline(list, item, { linkTicker = true, sentiment = "raw", timeOnly = false } = {}) {
  const li = el("li");
  li.append(headlineNode(item));
  const meta = el("div", "row-meta");
  if (linkTicker && item.symbol) {
    meta.append(link(companyPath(item.symbol), item.symbol, "ticker-link"));
    meta.append(document.createTextNode(" · "));
  } else if (item.symbol) {
    meta.append(document.createTextNode(`${item.symbol} · `));
  }
  if (sentiment === "uk") {
    meta.append(el("span", sentimentClassUk(item.sentiment_score), sentimentLabelUk(item.sentiment_score)));
  } else if (sentiment === "raw") {
    meta.append(el("span", sentimentClass(item.sentiment_score), sentimentLabel(item.sentiment_score)));
  }
  const when = timeOnly ? formatOsloClock(item.published_at) : formatOsloTime(item.published_at);
  meta.append(document.createTextNode(` · ${item.source} · ${when}`));
  li.append(meta);
  list.append(li);
}

function newsExternalLink(href, text) {
  if (!isHttpUrl(href)) {
    return el("span", "", text);
  }
  const anchor = el("a", "", text);
  anchor.href = href;
  anchor.rel = "noopener noreferrer";
  anchor.target = "_blank";
  return anchor;
}

function appendNewsAttribution(container, source) {
  const name = source.name || source.source || "Anime News Network";
  container.append(newsExternalLink(source.url, name));
  if (source.license) {
    container.append(document.createTextNode(" ("));
    container.append(newsExternalLink(source.license_url, source.license));
    container.append(document.createTextNode(")"));
  }
}

function animeNewsAttribution(item) {
  const node = el("span", "news-attribution");
  const attribution = item.attribution || {
    name: item.source || "Anime News Network",
    url: item.url,
  };
  appendNewsAttribution(node, {
    ...attribution,
    url: attribution.url || item.url,
  });
  return node;
}

function animeNewsSources(items, sources) {
  const node = el("p", "muted news-sources");
  let entries = Array.isArray(sources) ? sources : [];
  if (!entries.length) {
    const seen = new Set();
    entries = [];
    for (const item of items || []) {
      const source = item.source || "Anime News Network";
      if (!seen.has(source)) {
        seen.add(source);
        entries.push(item.attribution || { name: source, url: item.url });
      }
    }
  }
  if (!entries.length) {
    node.hidden = true;
    return node;
  }
  node.append(document.createTextNode("Джерела: "));
  entries.forEach((source, index) => {
    if (index > 0) {
      node.append(document.createTextNode(", "));
    }
    appendNewsAttribution(node, source);
  });
  return node;
}

function allowedAnimeNewsSummary(item, { allowAnn = false } = {}) {
  const summary = item && item.summary;
  if (
    !summary ||
    summary.ai_generated !== true ||
    typeof summary.uk !== "string" ||
    typeof summary.en !== "string" ||
    !summary.uk.trim() ||
    !summary.en.trim()
  ) {
    return null;
  }
  const licensed = item.source === "Yomimono" || item.source === "Cosmonauta Geek";
  const ann = allowAnn && item.source === "Anime News Network";
  if (!licensed && !ann) {
    return null;
  }
  return summary;
}

function animeNewsSummary(item, options = {}) {
  const summary = allowedAnimeNewsSummary(item, options);
  if (!summary) {
    return null;
  }
  const node = el("div", "news-ai-summary");
  node.append(el("div", "news-ai-summary-label", "Переказ, створений ШІ"));
  const ukrainian = el("p", "", summary.uk);
  ukrainian.lang = "uk";
  node.append(ukrainian);
  const details = el("details");
  details.append(el("summary", "", "English"));
  const english = el("p", "", summary.en);
  english.lang = "en";
  details.append(english);
  node.append(details);
  node.append(el("div", "muted news-ai-summary-note", "Текст джерела скорочено та перекладено."));
  return node;
}

const NEWS_ABBREVIATION = /(?:^|[\s(«“"])(?:\p{Lu}|Dr|Mr|Mrs|Ms|St|Jr|Sr|Vol|No|Ep|Pt|vs|Inc|Co|Ltd|Ent|т|ім|див|напр|тис|млн|млрд|рр|ст|вул|проф)\.$/u;
const NEWS_MONTH = /(?:^|[\s(«“"])(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|січ|лют|бер|квіт|трав|черв|лип|серп|вер|жовт|лист|груд)\.$/u;

function splitNewsSummary(text) {
  const clean = String(text).replace(/\*([^*\n]+)\*/g, "$1").trim();
  const boundary = /[.!?…]+[»”"’')\]]*\s+(?=[«“"'(\[*]*[\p{Lu}\p{N}])/gu;
  for (const match of clean.matchAll(boundary)) {
    const end = match.index + match[0].trimEnd().length;
    const lead = clean.slice(0, end);
    const rest = clean.slice(end).trim();
    if (NEWS_ABBREVIATION.test(lead) || (NEWS_MONTH.test(lead) && /^\p{N}/u.test(rest))) {
      continue;
    }
    return { lead, rest };
  }
  return { lead: clean, rest: "" };
}

function newsThumbnail(item) {
  const box = el("div", "news-thumb");
  const placeholder = () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute(
      "d",
      "M5 4h12v14a2 2 0 0 0 4 0V8h-4M19 20H7a2 2 0 0 1-2-2V4M8.5 8h5M8.5 12h5M8.5 16h3",
    );
    svg.append(path);
    box.replaceChildren(svg);
  };
  const poster = item.poster;
  if (poster && isStoredPosterPath(poster.url)) {
    const image = el("img");
    image.src = poster.url;
    image.alt = poster.title || "";
    image.loading = "lazy";
    image.decoding = "async";
    image.addEventListener("error", placeholder);
    box.append(image);
  } else {
    placeholder();
  }
  return box;
}

function newsDisclosure(label, className) {
  const details = el("details", className);
  details.append(el("summary", "", label));
  return details;
}

// CC BY 4.0 accepts attribution in any reasonable manner, so details may be collapsed.
function newsAttributionCollapsible(item) {
  const attribution = item.attribution || {};
  return (
    (item.source === "Yomimono" || item.source === "Cosmonauta Geek") &&
    attribution.license === "CC BY 4.0" &&
    isHttpUrl(attribution.license_url)
  );
}

function newsItemBody(item, { summary, language = "uk", when, withEnglish = false }) {
  const body = el("div", "news-body");
  const original = headlineNode(item);
  original.className = "news-lead";
  if (item.attribution && item.attribution.language) {
    original.lang = item.attribution.language;
  }
  const meta = el("div", "news-meta");
  const footer = el("div", "news-footer");
  footer.append(meta);
  const collapsible = Boolean(summary) && newsAttributionCollapsible(item);

  if (summary) {
    const { lead, rest } = splitNewsSummary(summary[language]);
    const headline = newsExternalLink(item.url, lead);
    headline.className = "news-lead";
    headline.lang = language;
    body.append(headline);
    if (rest) {
      const text = el("p", "news-text", rest);
      text.lang = language;
      body.append(text);
    }
    original.className = "news-original";
  } else {
    body.append(original);
  }

  const note = "Текст джерела скорочено та перекладено.";
  meta.append(
    collapsible
      ? newsExternalLink(item.attribution.url || item.url, item.attribution.name || item.source)
      : animeNewsAttribution(item),
  );
  if (when) {
    meta.append(document.createTextNode(` · ${when}`));
  }
  if (summary) {
    meta.append(document.createTextNode(" · "), el("span", "news-ai-label", "Переказ ШІ"));
  }

  if (summary && withEnglish) {
    const english = newsDisclosure("English", "news-disclosure news-english");
    const { lead, rest } = splitNewsSummary(summary.en);
    const text = el("p", "news-text", rest ? `${lead} ${rest}` : lead);
    text.lang = "en";
    english.append(text);
    footer.append(english);
  }
  if (collapsible) {
    const source = newsDisclosure("Джерело", "news-disclosure");
    const origin = el("p");
    origin.append("Оригінал: ", original);
    const license = el("p");
    license.append(
      "Ліцензія: ",
      newsExternalLink(item.attribution.license_url, item.attribution.license),
      `. ${note}`,
    );
    source.append(origin, license);
    footer.append(source);
  } else if (summary) {
    const origin = el("p", "news-origin");
    origin.append(original, ` · ${note}`);
    body.append(origin);
  }
  body.append(footer);
  return body;
}

function appendAnimeHeadline(list, item, options = {}) {
  const li = el("li", "news-item");
  li.append(
    newsThumbnail(item),
    newsItemBody(item, {
      summary: allowedAnimeNewsSummary(item, options),
      when: formatOsloClock(item.published_at),
      withEnglish: true,
    }),
  );
  list.append(li);
}

function melodicVoiceWhen(publishedAt) {
  const dayKey = osloDayKey(publishedAt);
  if (!dayKey) {
    return "";
  }
  return `${formatUkrainianDay(dayKey, { withYear: true })}, ${formatOsloClock(publishedAt)} Осло`;
}

function renderMelodicVoiceList(items, { limit = null } = {}) {
  const wrap = el("div", "news-reading melodicvoice-list");
  const stories = limit === null ? items || [] : (items || []).slice(0, limit);
  if (!stories.length) {
    wrap.append(el("p", "empty-line", MELODIC_EMPTY));
    return wrap;
  }
  const list = el("ul", "stack headline-list news-reading-list");
  for (const item of stories) {
    const li = el("li");
    li.append(link(melodicVoicePath(item.id), item.title, "headline"));
    const when = melodicVoiceWhen(item.published_at);
    if (when) {
      li.append(el("div", "row-meta", when));
    }
    list.append(li);
  }
  wrap.append(list);
  return wrap;
}

function renderMelodicVoiceBody(body) {
  const wrap = el("div", "melodicvoice-body");
  const paragraphs = String(body || "")
    .split(/\n{2,}/)
    .map((part) => part.trim())
    .filter(Boolean);
  for (const paragraph of paragraphs) {
    const node = el("p", "", paragraph);
    wrap.append(node);
  }
  return wrap;
}

async function readMelodicVoiceList() {
  try {
    const payload = await readJson("/api/v1/melodicvoice");
    return { items: payload.items || [], unavailable: false };
  } catch (_error) {
    return { items: [], unavailable: true };
  }
}

function groupNewsByOsloDay(items) {
  const groups = [];
  const byDay = new Map();
  const ordered = [...(items || [])].sort((left, right) =>
    String(right.published_at || "").localeCompare(String(left.published_at || "")),
  );
  for (const item of ordered) {
    const day = osloDayKey(item.published_at);
    if (!day) {
      continue;
    }
    if (!byDay.has(day)) {
      const group = { day, items: [] };
      byDay.set(day, group);
      groups.push(group);
    }
    byDay.get(day).items.push(item);
  }
  groups.sort((left, right) => right.day.localeCompare(left.day));
  return groups;
}

function renderGroupedNews(items, { kind = "anime", allowAnn = false } = {}) {
  const wrap = el("div", "news-reading");
  const groups = groupNewsByOsloDay(items);
  if (!groups.length) {
    wrap.append(el("p", "empty-line", kind === "anime" ? "Збережених аніме-новин ще немає." : "Заголовків акцій ще немає."));
    return wrap;
  }
  for (const group of groups) {
    const section = el("section", "news-day");
    section.append(el("h3", "news-day-title", newsDayLabel(group.day)));
    const list = el("ul", "stack headline-list news-reading-list");
    if (kind === "anime") {
      list.classList.add("news-items");
    }
    for (const item of group.items) {
      if (kind === "anime") {
        appendAnimeHeadline(list, item, { allowAnn });
      } else {
        appendHeadline(list, item, { sentiment: "uk", timeOnly: true });
      }
    }
    section.append(list);
    wrap.append(section);
  }
  return wrap;
}

function renderCompanyFacts(item) {
  const m = window.MvsMarketHistory;
  if (!item || !item.session_date) {
    return el("p", "empty-line", "Факти ще не збережені.");
  }
  const metrics = el("dl", "fact-stack");
  const fields = [
    ["День", m.percent(item.day_change), m.tone(item.day_change)],
    ["Період", m.percent(item.period_change), m.tone(item.period_change)],
    [
      "Обсяг",
      m.missing(item.volume)
        ? "немає"
        : Number(item.volume).toLocaleString("uk-UA", { maximumFractionDigits: 0 }),
      "",
    ],
    [
      "Настрій",
      m.plainNumber(item.news_sentiment),
      m.missing(item.news_sentiment) ? "" : sentimentClass(item.news_sentiment),
    ],
    ["До індексу", m.percent(item.vs_index), m.tone(item.vs_index)],
    ["Сесія", m.date(item.session_date), ""],
  ];
  for (const [label, value, tone] of fields) {
    const wrap = el("div");
    wrap.append(el("dt", "", label), el("dd", tone, value));
    metrics.append(wrap);
  }
  return metrics;
}

function renderDemoCompact(items, disclaimer) {
  const wrap = el("div");
  wrap.append(el("p", "muted", demoDisclaimerUk(disclaimer)));
  const list = el("ul", "stack");
  if (!items || items.length === 0) {
    list.append(el("li", "empty-line", "Демо-напряму ще немає."));
    wrap.append(list);
    return wrap;
  }
  for (const item of items) {
    const li = el("li");
    li.append(
      link(
        companyPath(item.symbol),
        `${item.symbol} · ${directionLabel(item.direction)}`,
        directionClass(item.direction),
      ),
    );
    list.append(li);
  }
  wrap.append(list);
  return wrap;
}

function isStoredPosterPath(value) {
  return typeof value === "string" && STORED_POSTER_PATH.test(value);
}

function emptyStoredTitle(title) {
  return {
    title,
    titleId: null,
    trending: null,
    popularity: null,
    posterUrl: "",
    snapshotDate: "",
  };
}

function rememberPoster(current, posterUrl) {
  if (!current.posterUrl && isStoredPosterPath(posterUrl)) {
    current.posterUrl = posterUrl;
  }
}

function storedTitleRecordKey(titleId, title) {
  const stored = storedTitleId(titleId);
  return stored ? `id:${stored}` : `name:${title}`;
}

function historyMatchesTitle(item, title) {
  const itemId = storedTitleId(item.title_id);
  const titleId = storedTitleId(title && title.titleId);
  if (itemId && titleId) {
    return itemId === titleId;
  }
  return Boolean(title) && item.title === title.title;
}

function isAnilistSource(source) {
  return source === "anilist_trending" || source === "anilist_popularity";
}

function applyAnilistMetric(current, source, value, snapshotDate) {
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
  if (source === "anilist_trending") {
    current.trending = value;
  }
  if (source === "anilist_popularity") {
    current.popularity = value;
  }
}

function storedAnimeTitles(mentions, trends) {
  const byKey = new Map();
  function rememberTitle(item, title) {
    const key = storedTitleRecordKey(item.title_id, title);
    const current = byKey.get(key) || emptyStoredTitle(title);
    const stored = storedTitleId(item.title_id);
    if (stored) {
      current.titleId = stored;
    }
    byKey.set(key, current);
    return current;
  }
  for (const item of trends.items || []) {
    if (item.subject_kind !== "title" || !item.title || !isAnilistSource(item.source)) {
      continue;
    }
    const current = rememberTitle(item, item.title);
    applyAnilistMetric(current, item.source, item.current_value, item.as_of_date);
    rememberPoster(current, item.poster_url);
  }
  for (const item of mentions.items || []) {
    if (item.kind !== "anime" || !item.title || !isAnilistSource(item.source)) {
      continue;
    }
    const current = rememberTitle(item, item.title);
    applyAnilistMetric(current, item.source, item.value, item.snapshot_date);
    rememberPoster(current, item.poster_url);
  }
  return [...byKey.values()].sort((left, right) => {
    const leftTrend = Number(left.trending);
    const rightTrend = Number(right.trending);
    const leftOk = Number.isFinite(leftTrend);
    const rightOk = Number.isFinite(rightTrend);
    if (leftOk && rightOk && leftTrend !== rightTrend) {
      return rightTrend - leftTrend;
    }
    if (leftOk !== rightOk) {
      return leftOk ? -1 : 1;
    }
    return left.title.localeCompare(right.title);
  });
}

function rankedTitles(titles, metric) {
  const key = metric === "popularity" ? "popularity" : "trending";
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

function snapshotDayCount(history, trends) {
  const days = new Set();
  for (const item of (history && history.items) || []) {
    if (item.snapshot_date && isAnilistSource(item.source)) {
      days.add(item.snapshot_date);
    }
  }
  if (days.size === 0) {
    for (const item of (trends && trends.items) || []) {
      if (!isAnilistSource(item.source)) {
        continue;
      }
      if (item.as_of_date) {
        days.add(item.as_of_date);
      }
      if (item.previous_date) {
        days.add(item.previous_date);
      }
    }
  }
  return days.size;
}

function latestSnapshotTitles(titles) {
  let latest = "";
  for (const item of titles || []) {
    if (item.snapshotDate && item.snapshotDate > latest) {
      latest = item.snapshotDate;
    }
  }
  if (!latest) {
    return [];
  }
  return (titles || []).filter((item) => item.snapshotDate === latest);
}

function titleHistoryDays(history, title, metric) {
  const source = metricSource(metric);
  const days = new Set();
  for (const item of (history && history.items) || []) {
    if (historyMatchesTitle(item, title) && item.source === source && item.snapshot_date) {
      days.add(item.snapshot_date);
    }
  }
  return days.size;
}

function titlesWithStoredLine(history, titles, metric) {
  return (titles || []).filter((item) => titleHistoryDays(history, item, metric) >= 2);
}

function titleLineReady(history, titles, metric) {
  return titlesWithStoredLine(history, titles, metric).length > 0;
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

function rankCaption(titles, snapshotDate) {
  const count = (titles || []).length;
  const dateText = snapshotDate ? formatUkrainianDay(snapshotDate, { withYear: true }) : "";
  const place = `Місце серед ${count} збережених тайтлів. Це не весь каталог AniList.`;
  return dateText ? `${place} Знімок ${dateText}.` : place;
}

function titleSeries(history, title, metric) {
  const source = metricSource(metric);
  const points = ((history && history.items) || [])
    .filter((item) => historyMatchesTitle(item, title) && item.source === source && item.snapshot_date)
    .map((item) => ({
      session_date: item.snapshot_date,
      value: item.value,
    }))
    .sort((left, right) => left.session_date.localeCompare(right.session_date));
  if (points.length < 2) {
    return points;
  }
  const filled = [];
  let cursor = points[0].session_date;
  const last = points[points.length - 1].session_date;
  const byDay = new Map(points.map((item) => [item.session_date, item]));
  while (cursor <= last) {
    filled.push(byDay.get(cursor) || { session_date: cursor, value: null });
    cursor = shiftDayKey(cursor, 1);
  }
  return filled;
}

function storedPosters(titles) {
  return (titles || []).map((item) => ({
    title: item.title,
    titleId: item.titleId || null,
    coverUrl: isStoredPosterPath(item.posterUrl) ? item.posterUrl : "",
  }));
}

function posterPlaceholder(title) {
  const box = el("div", "poster-placeholder");
  box.append(el("span", "", "Немає постера"));
  box.setAttribute("aria-label", `${title}: немає постера`);
  return box;
}

function renderPosterCard(item, placeholder = posterPlaceholder) {
  const figure = el("figure", "poster-card");
  if (item.rank) {
    const rank = el("span", "poster-rank", String(item.rank));
    rank.setAttribute("aria-label", `Місце ${item.rank}`);
    figure.append(rank);
  }
  if (item.coverUrl) {
    const image = el("img");
    image.src = item.coverUrl;
    image.alt = item.title;
    image.loading = "eager";
    image.addEventListener("error", () => {
      image.replaceWith(placeholder(item.title));
    });
    figure.append(image);
  } else {
    figure.append(placeholder(item.title));
  }
  const caption = el("figcaption", "", item.title);
  caption.title = item.title;
  figure.append(caption);
  const titleId = storedTitleId(item.titleId);
  if (!titleId) {
    return figure;
  }
  const anchor = link(titlePath(titleId), "", "poster-link");
  anchor.setAttribute(
    "aria-label",
    item.rank ? `${item.title}, місце ${item.rank}` : item.title,
  );
  anchor.append(figure);
  return anchor;
}

function titleTrendItems(trends, limit = TREND_PREVIEW) {
  const items = (trends.items || []).filter((item) => item.subject_kind === "title" && item.title);
  const trending = items.filter((item) => item.source === "anilist_trending");
  const pool = trending.length ? trending : items;
  const popularity = new Map();
  for (const item of items) {
    if (item.source === "anilist_popularity" && item.title) {
      popularity.set(storedTitleRecordKey(item.title_id, item.title), item.current_value);
    }
  }
  return pool.slice(0, limit).map((item) => ({
    ...item,
    popularity: popularity.get(storedTitleRecordKey(item.title_id, item.title)),
  }));
}

function titleTrendMeta(item) {
  const parts = [];
  if (item.history_status === "short") {
    parts.push(`${mentionLabel(item.source)} · ${formatTitleCount(item.current_value)}`);
  } else {
    parts.push(`${mentionLabel(item.source)} · згадки ${formatChange(item.mention_change)}`);
  }
  if (item.popularity !== undefined && item.popularity !== null && item.popularity !== "") {
    parts.push(`Популярність · ${formatTitleCount(item.popularity)}`);
  }
  if (item.as_of_date) {
    parts.push(formatUkrainianDay(item.as_of_date, { withYear: true }));
  }
  return parts.join(" · ");
}

function matchesStoredQuery(value, query) {
  return String(value || "")
    .toLocaleLowerCase("uk")
    .includes(query);
}

function renderTitleSearch(titles, headlines, posters) {
  const wrap = el("section", "title-search");
  wrap.setAttribute("role", "search");
  wrap.setAttribute("aria-label", "Пошук");
  const label = el("label", "title-search-label");
  const input = el("input", "title-search-input");
  input.type = "search";
  input.placeholder = "Знайти тайтл або новину";
  input.setAttribute("aria-label", "Знайти тайтл або новину");
  label.append(input);
  const results = el("div", "title-search-results");
  results.setAttribute("aria-live", "polite");
  wrap.append(label, results);

  const posterById = new Map(
    (posters || [])
      .filter((item) => storedTitleId(item.titleId))
      .map((item) => [storedTitleId(item.titleId), item]),
  );

  function renderResults() {
    const query = input.value.trim().toLocaleLowerCase("uk");
    results.replaceChildren();
    if (!query) {
      return;
    }
    const titleHits = (titles || []).filter((item) => matchesStoredQuery(item.title, query));
    const newsHits = (headlines || []).filter((item) => {
      const summary = allowedAnimeNewsSummary(item);
      return [decodeHtml(item.headline), summary?.uk, summary?.en].some((text) =>
        matchesStoredQuery(text, query),
      );
    });
    if (!titleHits.length && !newsHits.length) {
      results.append(el("p", "title-search-state", "Серед збережених тайтлів і новин нічого не знайдено."));
      return;
    }
    if (titleHits.length) {
      results.append(el("h3", "", "Тайтли"));
      const grid = el("div", "title-search-posters");
      for (const item of titleHits) {
        const titleId = storedTitleId(item.titleId);
        const poster = (titleId && posterById.get(titleId)) || {
          title: item.title,
          titleId,
          coverUrl: "",
        };
        grid.append(renderPosterCard(poster));
      }
      results.append(grid);
    }
    if (newsHits.length) {
      results.append(el("h3", "", "Аніме-новини"));
      const news = renderGroupedNews(newsHits, { kind: "anime" });
      for (const text of news.querySelectorAll(".news-disclosure p")) {
        if (matchesStoredQuery(text.textContent, query)) {
          text.closest("details").open = true;
        }
      }
      results.append(news);
    }
  }

  input.addEventListener("input", renderResults);
  renderResults();
  return wrap;
}

function metricToggle(metric, onChange) {
  const wrap = el("div", "tabs popularity-metrics");
  for (const [key, label] of [
    ["popularity", "Популярність"],
    ["trending", "У тренді"],
  ]) {
    const button = el("button", metric === key ? "active" : "", label);
    button.type = "button";
    button.addEventListener("click", () => onChange(key));
    wrap.append(button);
  }
  return wrap;
}

function modeToggle(mode, lineReady, onChange) {
  const wrap = el("div", "tabs popularity-modes");
  for (const [key, label] of [
    ["bars", "Смуги"],
    ["list", "Список"],
    ["line", "Лінія"],
  ]) {
    const button = el("button", mode === key ? "active" : "", label);
    button.type = "button";
    if (key === "line" && !lineReady) {
      button.disabled = true;
      button.title = "Лінію зміни ще не можна намалювати.";
    }
    button.addEventListener("click", () => {
      if (key === "line" && !lineReady) {
        return;
      }
      onChange(key);
    });
    wrap.append(button);
  }
  return wrap;
}

function rankTitleNode(item) {
  const titleId = storedTitleId(item.titleId);
  const name = titleId
    ? link(titlePath(titleId), item.title, "rank-title")
    : el("span", "rank-title", item.title);
  name.lang = "en";
  return name;
}

function renderRankBars(titles, metric, limit) {
  const ranked = rankedTitles(titles, metric).slice(0, limit);
  const key = metric === "popularity" ? "popularity" : "trending";
  const max = ranked.reduce((best, item) => Math.max(best, Number(item[key]) || 0), 0);
  const list = el("ol", "rank-bars");
  ranked.forEach((item, index) => {
    const row = el("li", "rank-bar");
    const value = Number(item[key]);
    const width = max > 0 && Number.isFinite(value) ? Math.max(2, (value / max) * 100) : 0;
    row.append(el("span", "rank-index", String(index + 1)));
    const body = el("div", "rank-body");
    body.append(rankTitleNode(item));
    const track = el("div", "rank-bar-track");
    const fill = el("div", "rank-bar-fill");
    fill.style.width = `${width}%`;
    track.append(fill);
    body.append(track);
    body.append(el("div", "rank-value", `${metricLabel(metric)} · ${formatTitleCount(item[key])}`));
    row.append(body);
    list.append(row);
  });
  return list;
}

function renderRankList(titles, metric, limit) {
  const ranked = rankedTitles(titles, metric).slice(0, limit);
  const key = metric === "popularity" ? "popularity" : "trending";
  const list = el("ol", "rank-list");
  ranked.forEach((item, index) => {
    const row = el("li");
    row.append(el("span", "rank-index", String(index + 1)));
    row.append(rankTitleNode(item));
    row.append(el("span", "rank-value", formatTitleCount(item[key])));
    list.append(row);
  });
  return list;
}

function renderPopularityChart({
  titles,
  lineTitles = titles,
  history,
  trends,
  limit = null,
  compact = false,
  showModes = true,
  onChange,
}) {
  const wrap = el("div", compact ? "popularity-chart compact" : "popularity-chart");
  const dayCount = snapshotDayCount(history, trends);
  const metric = state.popularityMetric === "popularity" ? "popularity" : "trending";
  const lineReady = titleLineReady(history, lineTitles, metric);
  if ((!titles.length && !lineReady) || dayCount === 0) {
    wrap.append(el("p", "empty-line", "Знімків AniList ще немає."));
    return wrap;
  }
  let mode = state.popularityMode;
  if (mode === "line" && !lineReady) {
    mode = "bars";
  }
  wrap.append(metricToggle(metric, (next) => {
    state.popularityMetric = next;
    onChange();
  }));
  if (showModes) {
    wrap.append(modeToggle(mode, lineReady, (next) => {
      state.popularityMode = next;
      onChange();
    }));
  }
  wrap.append(el("p", "muted", historyCopy(dayCount, lineReady, Boolean(history && history.truncated))));
  const snapshotDate = titles.find((item) => item.snapshotDate)?.snapshotDate || "";
  wrap.append(el("p", "muted rank-caption", rankCaption(titles, snapshotDate)));

  if (mode === "line" && lineReady) {
    const ranked = titlesWithStoredLine(history, lineTitles, metric).slice().sort((left, right) =>
      left.title.localeCompare(right.title),
    );
    if (
      !state.popularityTitle ||
      !ranked.some((item) => storedTitleRecordKey(item.titleId, item.title) === state.popularityTitle)
    ) {
      state.popularityTitle = ranked[0] ? storedTitleRecordKey(ranked[0].titleId, ranked[0].title) : "";
    }
    const label = el("label", "popularity-title-label");
    label.append(document.createTextNode("Тайтл"));
    const select = el("select", "popularity-title");
    for (const item of ranked) {
      const option = el("option", "", item.title);
      option.value = storedTitleRecordKey(item.titleId, item.title);
      if (option.value === state.popularityTitle) {
        option.selected = true;
      }
      select.append(option);
    }
    select.addEventListener("change", () => {
      state.popularityTitle = select.value;
      onChange();
    });
    label.append(select);
    wrap.append(label);
    const host = el("div", "chart popularity-line");
    wrap.append(host);
    const selected = ranked.find(
      (item) => storedTitleRecordKey(item.titleId, item.title) === state.popularityTitle,
    );
    const series = titleSeries(history, selected, metric);
    const drawLine = () => {
      if (!host.isConnected) {
        return;
      }
      drawChart(host, series, "value", { ukrainianDates: true, countValues: true });
    };
    if (host.isConnected) {
      drawLine();
    } else {
      window.requestAnimationFrame(drawLine);
    }
    wrap.append(el("p", "muted", "Лінія показує лише збережені дні. Пропущені дні не домальовуються."));
    if (selected && storedTitleId(selected.titleId)) {
      wrap.append(link(titlePath(selected.titleId), "сторінка тайтла"));
    }
    return wrap;
  }

  const shown = limit || titles.length;
  if (mode === "list") {
    wrap.append(renderRankList(titles, metric, shown));
  } else {
    wrap.append(renderRankBars(titles, metric, shown));
  }
  return wrap;
}

function renderTitleTrends(trends, limit = TREND_PREVIEW) {
  const wrap = el("div");
  const items = titleTrendItems(trends, limit);
  if (!items.length) {
    wrap.append(el("p", "empty-line", "Трендів ще немає."));
    return wrap;
  }
  const list = el("ul", "stack");
  for (const item of items) {
    const li = el("li");
    const name = el("div", "", item.title);
    name.lang = "en";
    li.append(name);
    li.append(el("div", "row-meta", titleTrendMeta(item)));
    list.append(li);
  }
  wrap.append(list);
  return wrap;
}

/* Homepage */

function homeMoreLink(anchor, text = "Усі") {
  const label = anchor.textContent;
  anchor.classList.add("home-more");
  anchor.setAttribute("aria-label", label);
  anchor.title = label;
  anchor.textContent = `${text} →`;
  return anchor;
}

function homeSection(id, title, more, className = "") {
  const section = card();
  section.classList.add("home-card");
  if (className) {
    section.classList.add(className);
  }
  const header = el("div", "home-card-header");
  const heading = el("h2", "", title);
  heading.id = `home-${id}-heading`;
  section.setAttribute("aria-labelledby", heading.id);
  const actions = el("div", "home-card-actions");
  actions.append(more);
  header.append(heading, actions);
  section.append(header);
  return { section, actions };
}

function homeToggle(label, options, selected, onChange) {
  const group = el("div", "home-toggle");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", label);
  const buttons = options.map(([key, text]) => {
    const button = el("button", "", text);
    button.type = "button";
    button.setAttribute("aria-pressed", String(key === selected));
    button.addEventListener("click", () => {
      for (const other of buttons) {
        other.setAttribute("aria-pressed", String(other === button));
      }
      onChange(key);
    });
    return button;
  });
  group.append(...buttons);
  return group;
}

function markHomeExtra(node, index) {
  if (index >= HOME_MOBILE_PREVIEW) {
    node.classList.add("home-extra");
  }
  return node;
}

function popularityTopPosters(titles, limit, metric = "popularity") {
  return rankedTitles(latestSnapshotTitles(titles), metric)
    .slice(0, limit)
    .map((item, index) => ({
      title: item.title,
      titleId: item.titleId || null,
      coverUrl: isStoredPosterPath(item.posterUrl) ? item.posterUrl : "",
      rank: index + 1,
      value: item[metric],
      snapshotDate: item.snapshotDate || "",
    }));
}

function homePosterPlaceholder(title) {
  const box = el("div", "poster-placeholder home-poster-placeholder");
  box.setAttribute("aria-hidden", "true");
  box.append(el("span", "", title));
  return box;
}

function renderHomePoster(item, metric) {
  const node = renderPosterCard(item, homePosterPlaceholder);
  const figure = node.matches("figure") ? node : node.querySelector("figure");
  const value = formatTitleCount(item.value);
  figure.append(el("div", "home-poster-value", value));
  if (node !== figure) {
    node.setAttribute(
      "aria-label",
      `${item.title}, місце ${item.rank}, ${metricLabel(metric)} ${value}`,
    );
  }
  return node;
}

function homeTitlesCaption(count, snapshotDate) {
  const word = count % 10 === 1 && count % 100 !== 11 ? "тайтла" : "тайтлів";
  const caption = `Дані AniList серед ${formatTitleCount(count)} ${word} сайту`;
  return snapshotDate ? `${caption} · ${formatUkrainianDay(snapshotDate)}` : caption;
}

function renderPopularityTop(titles, unavailable = false) {
  const more = homeMoreLink(newsLink("popularity", "Уся популярність"), "Уся популярність");
  const { section, actions } = homeSection("titles", "Популярні тайтли", more, "home-titles");
  const latest = latestSnapshotTitles(titles);
  const hasTitles = ["popularity", "trending"].some((metric) => rankedTitles(latest, metric).length);
  if (unavailable && !hasTitles) {
    section.append(el("p", "empty-line", "Не вдалося отримати тайтли."));
    return section;
  }
  const body = el("div", "home-titles-body");

  function paint(metric) {
    state.homeMetric = metric;
    const top = popularityTopPosters(latest, HOME_RANK_PREVIEW, metric);
    if (!top.length) {
      body.replaceChildren(
        el(
          "p",
          "empty-line",
          unavailable
            ? "Не вдалося отримати тайтли."
            : metric === "popularity"
            ? "Збереженого топу популярності ще немає."
            : "Збережених тайтлів у тренді ще немає.",
        ),
      );
      return;
    }
    const grid = el("div", "poster-grid home-posters");
    grid.append(...top.map((item) => renderHomePoster(item, metric)));
    const count = rankedTitles(latest, metric).length;
    body.replaceChildren(
      grid,
      el("p", "muted home-note", homeTitlesCaption(count, top[0].snapshotDate)),
    );
  }

  actions.prepend(
    homeToggle(
      "Показник",
      [
        ["popularity", "Популярні"],
        ["trending", "У тренді"],
      ],
      state.homeMetric,
      paint,
    ),
  );
  paint(state.homeMetric);
  section.append(body);
  return section;
}

function homeNewsWhen(publishedAt) {
  const dayKey = publishedAt ? osloDayKey(publishedAt) : "";
  return dayKey ? `${newsDayLabel(dayKey)}, ${formatOsloClock(publishedAt)}` : "";
}

function renderHomeStory(story) {
  const li = el("li", "home-news-item home-news-story");
  const body = el("div", "home-news-body");
  body.append(el("span", "home-badge", "MelodicVoice"));
  body.append(link(melodicVoicePath(story.id), story.title, "home-news-lead"));
  const when = homeNewsWhen(story.published_at);
  if (when) {
    body.append(el("div", "home-news-meta", when));
  }
  li.append(body);
  return li;
}

function renderHomeNewsItem(item, { language, featured }) {
  const li = el("li", featured ? "home-news-item news-item home-news-featured" : "home-news-item news-item");
  li.append(
    newsThumbnail(item),
    newsItemBody(item, {
      summary: allowedAnimeNewsSummary(item),
      language,
      when: homeNewsWhen(item.published_at),
    }),
  );
  return li;
}

function renderHomeNews({ headlines, unavailable, melodic }) {
  const more = homeMoreLink(newsLink("anime", "Усі аніме-новини"));
  const { section, actions } = homeSection("news", "Новини", more, "home-news");
  const stories = (melodic.items || []).slice(0, HOME_MELODIC_PREVIEW);
  const preview = groupNewsByOsloDay(headlines)
    .flatMap((group) => group.items)
    .slice(0, TITLE_NEWS_PREVIEW);
  const list = el("ul", "home-list home-news-list news-items");

  function paint(language) {
    state.homeNewsLanguage = language;
    list.replaceChildren(
      ...stories.map(renderHomeStory),
      ...preview.map((item, index) =>
        markHomeExtra(renderHomeNewsItem(item, { language, featured: index === 0 }), index),
      ),
    );
  }

  if (preview.some((item) => allowedAnimeNewsSummary(item))) {
    actions.prepend(
      homeToggle(
        "Мова переказу",
        [
          ["uk", "Укр"],
          ["en", "English"],
        ],
        state.homeNewsLanguage,
        paint,
      ),
    );
  }
  paint(state.homeNewsLanguage);
  if (list.children.length) {
    section.append(list);
  }
  if (unavailable) {
    section.append(el("p", "empty-line", "Не вдалося отримати аніме-новини."));
  } else if (!preview.length && !stories.length) {
    section.append(el("p", "empty-line", "Збережених аніме-новин ще немає."));
  }
  if (melodic.unavailable) {
    section.append(el("p", "empty-line home-note", MELODIC_UNAVAILABLE));
  } else if ((melodic.items || []).length > stories.length) {
    const all = newsLink("melodicvoice", "Усі новини MelodicVoice");
    all.className = "home-more home-news-all-stories";
    section.append(all);
  }
  return section;
}

function groupReleasesByDay(items) {
  const groups = [];
  for (const item of items) {
    const last = groups[groups.length - 1];
    if (last && last.day === item.event_date) {
      last.items.push(item);
    } else {
      groups.push({ day: item.event_date, items: [item] });
    }
  }
  return groups;
}

function renderHomeCalendar(calendar, unavailable) {
  const more = homeMoreLink(link(sitePath("/calendar"), "Увесь календар"));
  const { section } = homeSection("releases", "Найближчі релізи", more, "title-calendar");
  if (unavailable) {
    section.append(el("p", "empty-line", "Не вдалося отримати календар."));
    return section;
  }
  const upcoming = nearestUpcomingItems((calendar && calendar.items) || []);
  if (upcoming.length === 0) {
    section.append(
      el(
        "p",
        "empty-line",
        "Майбутніх дат ще немає. Календар наповниться, коли з’являться збережені прем’єри і фінали.",
      ),
    );
    return section;
  }
  const today = osloDate();
  let index = 0;
  for (const group of groupReleasesByDay(upcoming)) {
    const day = markHomeExtra(el("div", "home-release-day"), index);
    const heading = el("h3", "home-release-date");
    const time = el("time", "", calendarDayCaption(group.day, today) || formatUkrainianDay(group.day));
    time.dateTime = group.day;
    heading.append(time);
    const list = renderReleaseList(group.items, "release-list title-calendar-list", {
      showDate: false,
      eagerPoster: true,
    });
    for (const row of list.children) {
      markHomeExtra(row, index);
      index += 1;
    }
    day.append(heading, list);
    section.append(day);
  }
  return section;
}

function placeStatusBar(onHome) {
  const bar = document.querySelector(".status-bar");
  const view = document.getElementById("view");
  if (!bar || !view) {
    return;
  }
  document.body.classList.toggle("home-route", onHome);
  if (onHome) {
    view.after(bar);
  } else {
    view.before(bar);
  }
}

async function optionalJson(request) {
  try {
    return { payload: await request, unavailable: false };
  } catch (_error) {
    return { payload: null, unavailable: true };
  }
}

async function renderToday(view, currentRender = renderSequence) {
  const [status, mentions, trends, history, animeNews, calendar, melodic] = await Promise.all([
    optionalJson(readJson("/api/v1/status")),
    optionalJson(readJson("/api/v1/mentions")),
    optionalJson(readJson("/api/v1/trends")),
    optionalJson(readJson("/api/v1/mentions/history", { allow404: true })),
    optionalJson(readJson("/api/v1/anime-news")),
    optionalJson(readJson("/api/v1/calendar")),
    readMelodicVoiceList(),
  ]);
  if (currentRender !== renderSequence) return;
  setUpdated(status.payload);

  const storedTitles = storedAnimeTitles(mentions.payload || {}, trends.payload || {});
  const posters = storedPosters(storedTitles);
  const headlines = (animeNews.payload && animeNews.payload.items) || [];

  const page = el("div", "home-page");
  page.append(el("h1", "market-sr-only", "Тайтли"));
  if (status.payload && status.payload.stale) {
    const warning = el("p", "home-warning", "Дані можуть бути застарілими: оновлення зараз недоступне.");
    warning.setAttribute("role", "status");
    page.append(warning);
  }
  page.append(renderTitleSearch(storedTitles, headlines, posters));
  page.append(renderPopularityTop(storedTitles, mentions.unavailable || trends.unavailable));

  if (interestChanges) interestChanges.destroy();
  interestChanges = new window.MvsInterest.InterestChangesPreview({
    history: history.payload,
    pagePath: sitePath("/interest"),
    reload: reloadInterestHistory,
  });

  const columns = el("div", "home-columns");
  const side = el("div", "home-side");
  side.append(renderHomeCalendar(calendar.payload, calendar.unavailable), interestChanges.root);
  columns.append(
    renderHomeNews({
      headlines,
      unavailable: animeNews.unavailable,
      melodic,
    }),
    side,
  );
  page.append(columns);
  view.append(page);
}

function reloadInterestHistory() {
  cache.delete("/api/v1/mentions/history");
  return readJson("/api/v1/mentions/history");
}

async function renderInterestPage(view, currentRender) {
  const [status, history] = await Promise.all([
    readJson("/api/v1/status").catch(() => null),
    readJson("/api/v1/mentions/history").catch(() => null),
  ]);
  if (currentRender !== renderSequence) return;
  setUpdated(status);
  const initialTitleId = storedTitleId(new URLSearchParams(location.search).get("title"));
  interestChanges = new window.MvsInterest.InterestChangesView({
    history,
    titlePath,
    initialTitleId,
    reload: reloadInterestHistory,
  });
  view.append(interestChanges.root);
}

function renderIndexSummary(indexPayload, indexHistory) {
  const m = window.MvsMarketHistory;
  const section = card();
  section.classList.add("index-hero", "market-page");
  const heading = el("div", "market-page-heading");
  heading.append(el("h1", "", "Аніме Індекс"));
  heading.append(
    el("p", "muted", "Індекс зі збережених денних цін студій і видавців."),
  );
  section.append(heading);

  const index = indexPayload || {};
  const history = indexHistory || {};
  const currency = index.currency || history.currency || "";
  const base = m.missing(index.base_value) ? history.base_value : index.base_value;
  const start = index.start_date || history.start_date;
  const hasValue = !m.missing(index.value);

  const summary = el("dl", "market-summary");
  const add = (label, value, className = "", note = "") => {
    const group = el("div", className);
    group.append(el("dt", "", label), el("dd", "", value));
    if (note) group.append(el("dd", "market-summary-note", note));
    summary.append(group);
  };
  add(
    "Останнє збережене значення",
    hasValue ? m.money(index.value, currency) : "Індексу ще немає.",
    hasValue ? "market-summary-primary" : "market-summary-empty",
  );
  add("Зміна за день", hasValue ? m.percent(index.day_change) : "немає", hasValue ? m.tone(index.day_change) : "");
  add("Сесія", hasValue ? m.date(index.session_date) : "немає");
  add(
    "Базове значення",
    m.missing(base) ? "немає" : `${m.plainNumber(base)} ${currency}`.trim(),
    "",
    start ? `Початок: ${m.date(start)}` : "",
  );
  section.append(summary);

  if (hasValue && index.stale) {
    section.append(
      el(
        "p",
        "market-notice",
        `Збережене значення індексу за сесію ${m.date(index.session_date)} позначене як застаріле.`,
      ),
    );
  }
  return section;
}

function marketHistoryView(options) {
  const view = new window.MvsMarketHistory.MarketHistoryView({
    ...options,
    draw: (host, items, valueKey, market) => drawChart(host, items, valueKey, { market }),
    clear: () => {
      destroyChart();
      state.chartItems = [];
    },
  });
  state.marketHistory = view;
  return view;
}

function marketFactMismatch(price, fact) {
  return Boolean(price && fact && fact.session_date && fact.session_date !== price.session_date);
}

function marketDayChange(price) {
  if (
    price.day_change_session_date &&
    price.day_change_session_date !== price.session_date
  ) {
    return null;
  }
  return price.day_change;
}

function marketStaleCell(text, stale) {
  const wrap = el("span", "", text);
  if (stale) wrap.append(el("span", "market-inline-stale", "Застарілі дані"));
  return wrap;
}

function renderCompanyTable(prices, facts) {
  const m = window.MvsMarketHistory;
  const section = card("Ціни компаній");
  section.classList.add("market-page", "market-companies");
  const items = (prices && prices.items) || [];
  if (!items.length) {
    section.append(el("p", "empty-line", "Цін ще немає."));
    return section;
  }

  const factBySymbol = new Map(((facts && facts.items) || []).map((item) => [item.symbol, item]));
  const rows = items.map((price) => ({ price, fact: factBySymbol.get(price.symbol) || {} }));
  const intro = el("div", "market-section-toolbar");
  const description = el("div");
  description.append(el("p", "muted", "Оберіть рядок, щоб відкрити графік компанії."));
  const sessions = new Set(items.map((item) => item.session_date).filter(Boolean));
  if (sessions.size > 1) {
    description.append(
      el("p", "row-meta", "Збережені сесії компаній відрізняються. Для кожної компанії вказано її дату."),
    );
  }
  intro.append(description);

  const mismatched = rows.filter(({ price, fact }) => marketFactMismatch(price, fact));
  if (mismatched.length) {
    description.append(
      el(
        "p",
        "row-meta market-mismatch",
        "Додаткові показники деяких компаній збережено за інші дати, ніж їхні ціни: " +
          mismatched
            .map(({ price, fact }) => `${price.symbol} — ${m.date(fact.session_date)}`)
            .join("; ") +
          ".",
      ),
    );
  }

  const extra = (key) => (row) => row.fact[key];
  const columns = [
    {
      label: "Тікер",
      className: "market-ticker",
      render: ({ price }) => link(companyPath(price.symbol), price.symbol),
    },
    {
      label: "Назва",
      className: "market-company-name",
      render: ({ price }) => price.name_uk || price.name_en || "немає",
    },
    {
      label: "Ціна закриття",
      numeric: true,
      render: ({ price }) => (m.missing(price.close) ? "ціни ще немає" : m.number(price.close)),
    },
    { label: "Валюта", render: ({ price }) => price.currency || "немає" },
    {
      label: "Зміна за день",
      numeric: true,
      render: ({ price }) => m.percent(marketDayChange(price)),
      tone: ({ price }) => m.tone(marketDayChange(price)),
    },
    {
      label: "Сесія",
      render: ({ price }) =>
        marketStaleCell(m.date(price.session_date), Boolean(price.stale && !m.missing(price.close))),
    },
    {
      label: "Зміна за період",
      numeric: true,
      extra: true,
      render: (row) => m.percent(extra("period_change")(row)),
      tone: (row) => m.tone(extra("period_change")(row)),
    },
    {
      label: "Обсяг",
      numeric: true,
      extra: true,
      render: ({ price, fact }) => {
        const volume =
          marketFactMismatch(price, fact) || m.missing(fact.volume) ? price.volume : fact.volume;
        return m.missing(volume) ? "немає" : Number(volume).toLocaleString("uk-UA", { maximumFractionDigits: 0 });
      },
    },
    {
      label: "Настрій",
      numeric: true,
      extra: true,
      render: ({ fact }) => m.plainNumber(fact.news_sentiment),
      tone: ({ fact }) => (m.missing(fact.news_sentiment) ? "" : sentimentClass(fact.news_sentiment)),
    },
    {
      label: "До індексу",
      numeric: true,
      extra: true,
      render: ({ fact }) => m.percent(fact.vs_index),
      tone: ({ fact }) => m.tone(fact.vs_index),
    },
  ];

  const tbl = m.table("Збережені ціни компаній", columns, rows, {
    className: "market-company-table",
    onRowClick: (event, tr) => {
      if (event.target.closest("a") || event.button !== 0) return;
      if (window.getSelection && String(window.getSelection()).length) return;
      const anchor = tr.querySelector("a[data-link]");
      if (!anchor) return;
      if (event.ctrlKey || event.metaKey || event.shiftKey) {
        window.open(anchor.href, "_blank", "noopener");
        return;
      }
      anchor.click();
    },
  });
  tbl.querySelector("caption").classList.add("market-sr-only");

  const buttons = el("div", "market-buttons");
  const toggle = el("button", "", "Додаткові показники");
  toggle.type = "button";
  toggle.setAttribute("aria-pressed", "false");
  const note = el(
    "p",
    "row-meta",
    "Зміна за період охоплює до 20 збережених сесій. «До індексу» — різниця між денною зміною компанії та денною зміною індексу.",
  );
  note.hidden = true;
  toggle.addEventListener("click", () => {
    const expanded = toggle.getAttribute("aria-pressed") !== "true";
    toggle.setAttribute("aria-pressed", String(expanded));
    tbl.classList.toggle("show-extra", expanded);
    note.hidden = !expanded;
  });
  buttons.append(toggle);
  intro.append(buttons);
  section.append(intro, tbl, note);
  return section;
}

function marketDirection(direction) {
  if (direction === "up") return "вгору";
  if (direction === "down") return "вниз";
  if (direction === "flat") return "рівно";
  return "немає";
}

function renderDemoJournal(items, disclaimer) {
  const m = window.MvsMarketHistory;
  const wrap = el("div", "market-demo");
  wrap.append(el("p", "muted", demoDisclaimerUk(disclaimer)));
  if (!items || items.length === 0) {
    wrap.append(el("p", "empty-line", "Демо-напряму ще немає."));
    return wrap;
  }
  const notes = [...new Set(items.map((item) => demoHistoryNoteUk(item.history_note)).filter(Boolean))];
  if (notes.length) wrap.append(el("p", "muted", notes.join(" ")));
  const tbl = m.table(
    "Демонстраційні записи журналу",
    [
      {
        label: "Тікер",
        className: "market-ticker",
        render: (item) => link(companyPath(item.symbol), item.symbol),
      },
      { label: "Сесія", render: (item) => m.date(item.session_date) },
      {
        label: "Демонстраційний напрям",
        render: (item) => marketDirection(item.direction),
        tone: (item) => directionClass(item.direction),
      },
      { label: "Кінець демонстраційного періоду", render: (item) => m.date(item.horizon_end) },
      {
        label: "Пізніший результат",
        render: (item) => (item.outcome ? marketDirection(item.outcome) : "ще немає"),
      },
    ],
    items,
    { className: "market-demo-table" },
  );
  tbl.querySelector("caption").classList.add("market-sr-only");
  wrap.append(tbl);
  return wrap;
}

function renderCompanyDemo(items, disclaimer) {
  const m = window.MvsMarketHistory;
  const wrap = el("div", "market-demo");
  wrap.append(el("p", "muted", demoDisclaimerUk(disclaimer)));
  if (!items.length) {
    wrap.append(el("p", "empty-line", "Демо-напряму ще немає."));
    return wrap;
  }
  const item = items[0];
  const note = demoHistoryNoteUk(item.history_note);
  if (note) wrap.append(el("p", "muted", note));
  const metrics = el("dl", "fact-stack");
  for (const [label, value, tone] of [
    ["Сесія", m.date(item.session_date), ""],
    ["Демонстраційний напрям", marketDirection(item.direction), directionClass(item.direction)],
    ["Кінець демонстраційного періоду", m.date(item.horizon_end), ""],
    ["Пізніший результат", item.outcome ? marketDirection(item.outcome) : "ще немає", ""],
  ]) {
    const group = el("div");
    group.append(el("dt", "", label), el("dd", tone, value));
    metrics.append(group);
  }
  wrap.append(metrics);
  return wrap;
}

async function renderPrices(view) {
  for (const path of [
    "/api/v1/status",
    "/api/v1/prices",
    "/api/v1/facts",
    "/api/v1/demo",
    "/api/v1/index",
    "/api/v1/index/history",
  ]) {
    cache.delete(path);
  }
  const [status, prices, facts, demo, indexPayload, indexHistory] = await Promise.all([
    readJson("/api/v1/status"),
    readJson("/api/v1/prices"),
    readJson("/api/v1/facts").catch(() => null),
    readJson("/api/v1/demo").catch(() => null),
    readJson("/api/v1/index"),
    readJson("/api/v1/index/history"),
  ]);
  setUpdated(status);
  const historyItems = (indexHistory && indexHistory.items) || [];
  const section = renderIndexSummary(indexPayload, indexHistory);
  const currency = (indexHistory && indexHistory.currency) || (indexPayload && indexPayload.currency) || "";
  const history = marketHistoryView({
    id: "index-chart",
    title: "Історія індексу",
    items: historyItems,
    valueKey: "value",
    valueLabel: "Значення індексу",
    currency,
    emptyText: "Збереженої історії індексу ще немає.",
  });
  section.append(history.root);
  view.append(section);
  view.append(renderCompanyTable(prices, facts));
  if (!facts) {
    view.lastElementChild.append(
      el("p", "row-meta", "Додаткові показники компаній зараз недоступні."),
    );
  }

  const demoCard = card("Демонстраційний журнал");
  demoCard.classList.add("market-page");
  if (demo) {
    demoCard.append(renderDemoJournal(demo.items || [], demo.disclaimer));
  } else {
    demoCard.append(el("p", "empty-line", "Демонстраційний журнал зараз недоступний."));
  }
  view.append(demoCard);
  history.render();
}

async function renderCompany(view, symbol) {
  for (const path of [
    "/api/v1/status",
    `/api/v1/companies/${encodeURIComponent(symbol)}`,
    `/api/v1/prices?symbol=${encodeURIComponent(symbol)}`,
    `/api/v1/prices/history?symbol=${encodeURIComponent(symbol)}`,
    "/api/v1/facts",
    "/api/v1/demo",
    "/api/v1/news",
    "/api/v1/calendar",
  ]) {
    cache.delete(path);
  }
  const [status, company, prices, history, facts, demo, news, calendar] = await Promise.all([
    readJson("/api/v1/status"),
    readJson(`/api/v1/companies/${encodeURIComponent(symbol)}`, { allow404: true }),
    readJson(`/api/v1/prices?symbol=${encodeURIComponent(symbol)}`, { allow404: true }),
    readJson(`/api/v1/prices/history?symbol=${encodeURIComponent(symbol)}`, { allow404: true }),
    readJson("/api/v1/facts"),
    readJson("/api/v1/demo"),
    readJson("/api/v1/news"),
    readJson("/api/v1/calendar"),
  ]);
  setUpdated(status);

  if (!company && !prices) {
    const missing = card();
    missing.append(el("h1", "", "Невідомий тікер"));
    missing.append(el("p", "muted", `Компанії ${symbol} немає в збережених даних.`));
    missing.append(link(sitePath("/prices"), "Аніме Індекс"));
    view.append(missing);
    return;
  }

  const m = window.MvsMarketHistory;
  const price = prices && prices.items && prices.items[0] ? prices.items[0] : null;
  const fact = (facts.items || []).find((item) => item.symbol === symbol);
  const dayChange = price ? marketDayChange(price) : null;
  const name = (company && company.name_en) || (price && price.name_en) || symbol;
  const layout = board("company-board");
  const hero = card();
  hero.classList.add("company-hero", "market-page");
  hero.append(link(sitePath("/prices"), "Аніме Індекс", "back-link"));
  hero.append(el("h1", "", `${name}`));
  const quote = el("p", "quote-line");
  quote.append(el("span", "muted", symbol));
  if (price && !m.missing(price.close)) {
    quote.append(el("strong", "", m.money(price.close, price.currency)));
    quote.append(
      el("span", `delta ${m.tone(dayChange)}`.trim(), m.percent(dayChange)),
    );
    if (price.session_date) {
      quote.append(el("span", "muted", `сесія ${m.date(price.session_date)}`));
    }
  } else {
    quote.append(el("span", "muted", "Ціни ще немає."));
  }
  hero.append(quote);
  if (
    price &&
    !m.missing(price.day_change) &&
    price.day_change_session_date &&
    price.day_change_session_date !== price.session_date
  ) {
    hero.append(
      el(
        "p",
        "row-meta market-mismatch",
        `Зміну за день для цієї ціни не збережено. Остання збережена зміна стосується сесії ${m.date(price.day_change_session_date)}.`,
      ),
    );
  }
  if (price && price.stale && !m.missing(price.close)) {
    hero.append(
      el(
        "p",
        "market-notice",
        `Збережена ціна закриття за сесію ${m.date(price.session_date)} позначена як застаріла.`,
      ),
    );
  }
  const marketHistory = marketHistoryView({
    id: "company-chart",
    title: "Історія цін закриття",
    items: (history && history.items) || [],
    valueKey: "close",
    valueLabel: "Ціна закриття",
    currency: (history && history.currency) || (price && price.currency) || "",
    emptyText: "Збережених денних закриттів ще немає.",
  });
  hero.append(marketHistory.root);
  view.append(hero);

  const factsCard = card("Факти");
  factsCard.classList.add("company-facts");
  factsCard.append(renderCompanyFacts(fact));
  layout.left.append(factsCard);

  const demoItem = (demo.items || []).find((item) => item.symbol === symbol);
  const demoCard = card("Демонстраційний журнал");
  demoCard.classList.add("company-demo");
  demoCard.append(renderCompanyDemo(demoItem ? [demoItem] : [], demo.disclaimer));
  if (demoItem && demoItem.mode === "insufficient" && !demoItem.history_note) {
    demoCard.append(el("p", "empty-line", "Даних ще мало."));
  }
  layout.left.append(demoCard);

  const titlesCard = card("Тайтли і студії");
  titlesCard.classList.add("company-titles");
  const titles = (company && company.titles) || [];
  const studios = (company && company.studios) || [];
  if (titles.length === 0 && studios.length === 0) {
    titlesCard.append(el("p", "empty-line", "Прив’язаних тайтлів і студій ще немає."));
  } else {
    if (titles.length) {
      titlesCard.append(el("h3", "", "Тайтли"));
      const titleList = el("ul", "stack company-title-list");
      for (const item of titles) {
        const li = el("li", "");
        const name = titleDisplayName(item);
        const id = storedTitleId(item.id);
        li.append(id ? link(titlePath(id), name) : el("span", "", name));
        titleList.append(li);
      }
      titlesCard.append(titleList);
    }
    if (studios.length) {
      titlesCard.append(el("p", "", `Студії: ${studios.map((item) => item.name_en).join(", ")}`));
    }
  }
  layout.right.append(titlesCard);

  const newsCard = card("Новини");
  newsCard.classList.add("company-news");
  const tickerNews = (news.items || []).filter((item) => item.symbol === symbol);
  const newsList = el("ul", "stack headline-list");
  if (tickerNews.length === 0) {
    newsList.append(el("li", "empty-line", "Новин цього тікера ще немає."));
  } else {
    for (const item of tickerNews) {
      appendHeadline(newsList, item, { linkTicker: false });
    }
  }
  newsCard.append(newsList);
  layout.center.append(newsCard);

  const calendarCard = card("Календар");
  calendarCard.classList.add("company-calendar");
  const events = (calendar.items || []).filter((item) => item.symbol === symbol);
  if (events.length === 0) {
    calendarCard.append(el("p", "empty-line", "Подій цього тікера ще немає."));
  } else {
    const list = el("ul", "stack");
    for (const item of events) {
      const eventItem = el(
        "li",
        "",
        `${m.date(item.event_date)} · ${calendarKindLabelUk(item)} · ${item.title_uk || item.title_en}`,
      );
      if (item.source_url && window.MvsSupplemental) {
        eventItem.append(window.MvsSupplemental.credit(item));
      }
      list.append(eventItem);
    }
    calendarCard.append(list);
  }
  layout.right.append(calendarCard);
  view.append(layout.wrap);

  marketHistory.render();
}

function renderNewsBlocks(
  view,
  animeNews,
  news,
  mentions,
  trends,
  history,
  animeNewsUnavailable,
  melodic,
) {
  const section = el("div", "news-screen");
  const heading = card();
  heading.append(el("h1", "", "Новини"));
  heading.append(
    el(
      "p",
      "muted",
      "Новини MelodicVoice публікує цей сайт. Аніме-новини з кількох видань і біржові заголовки зібрані окремо.",
    ),
  );
  if (state.newsTab === "mentions" || state.newsTab === "trends") {
    state.newsTab = "popularity";
  }
  const tabs = el("div", "tabs news-tabs");
  const panels = {
    melodicvoice: card("MelodicVoice news"),
    anime: card("Аніме-новини"),
    headlines: card("Заголовки акцій"),
    popularity: card("Популярність"),
  };
  panels.melodicvoice.classList.add("news-panel", "news-reading-panel", "melodicvoice-panel");
  panels.anime.classList.add("news-panel", "news-reading-panel");
  panels.headlines.classList.add("news-panel");
  panels.popularity.classList.add("news-panel", "popularity-panel");
  panels.melodicvoice.dataset.newsPanel = "melodicvoice";
  panels.anime.dataset.newsPanel = "anime";
  panels.headlines.dataset.newsPanel = "headlines";
  panels.popularity.dataset.newsPanel = "popularity";
  const labels = [
    ["melodicvoice", "MelodicVoice"],
    ["anime", "Аніме"],
    ["headlines", "Заголовки акцій"],
    ["popularity", "Популярність"],
  ];
  for (const [key, label] of labels) {
    const button = el("button", state.newsTab === key ? "active" : "", label);
    button.type = "button";
    button.addEventListener("click", () => {
      state.newsTab = key;
      const next = newsPath(key);
      if (`${location.pathname}${location.search}` !== next) {
        window.history.replaceState({}, "", next);
      }
      render();
    });
    tabs.append(button);
  }
  heading.append(tabs);
  section.append(heading);

  if (melodic.unavailable) {
    panels.melodicvoice.append(el("p", "empty-line", MELODIC_UNAVAILABLE));
  } else {
    panels.melodicvoice.append(renderMelodicVoiceList(melodic.items));
  }

  if (animeNewsUnavailable) {
    panels.anime.append(el("p", "empty-line", "Не вдалося отримати аніме-новини."));
  } else {
    panels.anime.append(animeNewsSources(animeNews.items || [], animeNews.sources));
    const editorial =
      typeof animeNews.editorial_content === "string" ? animeNews.editorial_content.trim() : "";
    if (editorial) {
      const original = el("div", "news-editorial");
      original.append(el("h3", "", "Від редакції"));
      original.append(renderMelodicVoiceBody(editorial));
      panels.anime.append(original);
    }
    panels.anime.append(
      renderGroupedNews(animeNews.items || [], { kind: "anime", allowAnn: Boolean(editorial) }),
    );
  }

  panels.headlines.append(el("p", "muted", "Біржові заголовки компаній з цього індексу."));
  panels.headlines.append(renderGroupedNews(news.items || [], { kind: "stock" }));

  const storedTitles = storedAnimeTitles(mentions, trends);
  const chartTitles = latestSnapshotTitles(storedTitles);
  const chartHost = el("div", "popularity-host");
  panels.popularity.append(chartHost);
  const paintNewsChart = () => {
    chartHost.replaceChildren(
      renderPopularityChart({
        titles: chartTitles,
        lineTitles: storedTitles,
        history,
        trends,
        showModes: true,
        onChange: paintNewsChart,
      }),
    );
  };
  paintNewsChart();
  panels.popularity.append(link(sitePath("/ranking"), "Рейтинг"));

  const grid = el("div", "news-layout");
  grid.append(panels.melodicvoice, panels.anime, panels.headlines, panels.popularity);
  const wide = isWideScreen();
  for (const [key, panel] of Object.entries(panels)) {
    panel.hidden = !wide && state.newsTab !== key;
  }
  section.append(grid);
  view.append(section);
}

async function renderNews(view) {
  const [status, news, mentions, trends] = await Promise.all([
    readJson("/api/v1/status"),
    readJson("/api/v1/news"),
    readJson("/api/v1/mentions"),
    readJson("/api/v1/trends"),
  ]);
  setUpdated(status);
  let animeNews = { items: [] };
  let animeNewsUnavailable = false;
  try {
    animeNews = await readJson("/api/v1/anime-news");
  } catch (_error) {
    animeNewsUnavailable = true;
  }
  let mentionHistory = null;
  try {
    mentionHistory = await readJson("/api/v1/mentions/history", { allow404: true });
  } catch (_error) {
    mentionHistory = null;
  }
  const melodic = await readMelodicVoiceList();
  renderNewsBlocks(
    view,
    animeNews,
    news,
    mentions,
    trends,
    mentionHistory,
    animeNewsUnavailable,
    melodic,
  );
}

async function renderMelodicVoiceStory(view, storyId) {
  const status = await readJson("/api/v1/status").catch(() => null);
  setUpdated(status);
  const payload = await readJson(`/api/v1/melodicvoice/${storyId}`, { allow404: true });
  const section = card();
  section.classList.add("melodicvoice-story");
  if (!payload) {
    section.append(el("h1", "", "Історію не знайдено"));
    section.append(el("p", "muted", "Опублікованої історії MelodicVoice з цією адресою немає."));
    section.append(newsLink("melodicvoice", "до новин MelodicVoice"));
    view.append(section);
    return;
  }
  section.append(el("p", "muted", "MelodicVoice news"));
  section.append(el("h1", "", payload.title));
  const when = melodicVoiceWhen(payload.published_at);
  if (when) {
    section.append(el("p", "row-meta", when));
  }
  section.append(renderMelodicVoiceBody(payload.body));
  section.append(newsLink("melodicvoice", "до новин MelodicVoice"));
  view.append(section);
}

function upcomingItems(items) {
  const today = osloDate();
  return (items || [])
    .filter((item) => item.event_date && item.event_date >= today)
    .sort((left, right) => String(left.event_date).localeCompare(String(right.event_date)));
}

function nearestUpcomingItems(items, limit = HOME_CALENDAR_PREVIEW) {
  return upcomingItems(items).slice(0, limit);
}

function formatReleaseDate(value) {
  if (!value) {
    return "";
  }
  const parsed = new Date(`${value}T12:00:00Z`);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed
    .toLocaleDateString("uk-UA", {
      day: "numeric",
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    })
    .replace(/\s*р\.$/u, "");
}

function calendarTitleName(item) {
  const ukrainian = String(item.title_uk || "").trim();
  const english = String(item.title_en || "").trim();
  if (ukrainian && english && ukrainian !== english) {
    return ukrainian;
  }
  return ukrainian || english;
}

function releasePoster(item, { eager = false } = {}) {
  const title = calendarTitleName(item) || "Тайтл";
  const posterUrl = isStoredPosterPath(item.poster_url) ? item.poster_url : "";
  const frame = el("div", "release-poster");
  if (posterUrl) {
    const image = el("img");
    image.src = posterUrl;
    image.alt = title;
    image.loading = eager ? "eager" : "lazy";
    image.addEventListener("error", () => {
      image.replaceWith(releasePosterEmpty(title));
    });
    frame.append(image);
    return frame;
  }
  frame.append(releasePosterEmpty(title));
  return frame;
}

function releasePosterEmpty(title) {
  const box = el("div", "release-poster-empty");
  box.setAttribute("aria-label", `${title}: немає постера`);
  return box;
}

function renderReleaseCard(item, { showDate = true, eagerPoster = false } = {}) {
  const title = calendarTitleName(item);
  const kind = calendarKindLabelUk(item);
  const titleId = storedTitleId(item.title_id);
  const related = String(item.related_title_uk || item.related_title || "").trim();
  const cardNode = titleId ? link(titlePath(titleId), "", "release-card") : el("article", "release-card");
  if (item.kind) {
    cardNode.classList.add(`release-kind-${item.kind}`);
  }
  if (titleId) {
    const labelParts = [];
    if (showDate && item.event_date) {
      labelParts.push(formatReleaseDate(item.event_date));
    }
    if (kind) {
      labelParts.push(kind);
    }
    labelParts.push(title);
    if (related && related !== title) {
      labelParts.push(related);
    }
    cardNode.setAttribute("aria-label", labelParts.join(", "));
  }
  cardNode.append(releasePoster(item, { eager: eagerPoster }));

  const body = el("div", "release-card-body");
  if (showDate) {
    const date = el("time", "release-date", formatReleaseDate(item.event_date));
    if (item.event_date) {
      date.dateTime = item.event_date;
    }
    body.append(date);
  }
  const kindBadge = el("span", "release-kind", kind);
  const heading = el("h3", "release-title", title);
  heading.title = title;
  if (!titleId && item.symbol) {
    const titleLink = link(companyPath(item.symbol), title, "release-title-link");
    titleLink.title = title;
    heading.replaceChildren(titleLink);
  }
  body.append(kindBadge, heading);

  if (related && related !== title) {
    const relatedLine = el("p", "release-related", related);
    relatedLine.title = related;
    body.append(relatedLine);
  }
  cardNode.append(body);
  return cardNode;
}

function appendReleaseCredit(container, release, item) {
  if (!item.source_url || !window.MvsSupplemental) {
    return;
  }
  const credit = window.MvsSupplemental.credit(item);
  // A release card can itself be a link, so place attribution outside that link.
  if (release.tagName === "A") {
    container.append(credit);
  } else {
    (release.querySelector(".release-card-body") || release).append(credit);
  }
}

function renderReleaseList(items, className, { showDate = true, eagerPoster = false } = {}) {
  const list = el("ul", className);
  for (const item of items) {
    const li = el("li");
    const release = renderReleaseCard(item, { showDate, eagerPoster });
    li.append(release);
    appendReleaseCredit(li, release, item);
    list.append(li);
  }
  return list;
}

function calendarDayCaption(dayKey, today) {
  if (dayKey === today) {
    return "Сьогодні";
  }
  if (dayKey === shiftDayKey(today, 1)) {
    return "Завтра";
  }
  return "";
}

function renderCalendarWeekCard(item) {
  const title = calendarTitleName(item);
  const kind = calendarKindLabelUk(item);
  const titleId = storedTitleId(item.title_id);
  const cardNode = el("article", "release-card calendar-week-card");
  if (item.kind) {
    cardNode.classList.add(`release-kind-${item.kind}`);
  }
  cardNode.append(releasePoster(item));

  const body = el("div", "release-card-body");
  const kindBadge = el("span", "release-kind", kind);
  const heading = el("h3", "release-title", title);
  heading.title = title;
  if (titleId) {
    heading.replaceChildren(link(titlePath(titleId), title, "release-title-link"));
    heading.title = title;
  }
  body.append(kindBadge, heading);
  if (item.symbol) {
    body.append(link(companyPath(item.symbol), item.symbol, "calendar-week-company"));
  }
  if (item.source_url && window.MvsSupplemental) {
    body.append(window.MvsSupplemental.credit(item));
  }
  cardNode.append(body);
  return cardNode;
}

function renderCalendarWeekBoard(items, monday, kind) {
  const api = calendarWeekApi();
  const wrap = el("div", "calendar-week");
  if (!api) {
    wrap.append(el("p", "empty-line", "Календар зараз недоступний."));
    return wrap;
  }
  const today = osloDate();
  const days = api.weekDays(monday);
  const visible = api.filterByKind(api.eventsInWeek(items, monday), kind);
  const grouped = api.groupByDay(visible, days);
  const board = el("div", "calendar-week-days");
  for (const day of days) {
    const column = el("section", "calendar-week-day");
    if (day === today) {
      column.classList.add("is-today");
    }
    const heading = el("h2", "calendar-week-day-heading");
    heading.append(el("span", "calendar-week-weekday", api.weekdayLabelUk(day)));
    const date = el("time", "calendar-week-date", api.formatDayUk(day));
    date.dateTime = day;
    heading.append(date);
    const caption = calendarDayCaption(day, today);
    if (caption) {
      heading.append(el("span", "calendar-week-caption", caption));
    }
    column.append(heading);
    const dayItems = grouped[day] || [];
    if (dayItems.length === 0) {
      column.append(el("p", "calendar-week-empty", "Немає збережених подій."));
    } else {
      const list = el("ul", "release-list calendar-week-list");
      for (const item of dayItems) {
        const li = el("li");
        li.append(renderCalendarWeekCard(item));
        list.append(li);
      }
      column.append(list);
    }
    board.append(column);
  }
  wrap.append(board);
  return wrap;
}

function renderCalendarToolbar(monday, kind, items) {
  const api = calendarWeekApi();
  const toolbar = el("div", "calendar-week-toolbar");
  if (!api) {
    return toolbar;
  }
  const today = osloDate();
  const currentMonday = api.mondayOf(today);
  const previousMonday = api.shiftDayKey(monday, -7);
  const nextMonday = api.shiftDayKey(monday, 7);
  const nav = el("div", "calendar-week-nav");
  nav.append(link(calendarPath({ week: previousMonday, kind }), "Попередній тиждень"));
  if (monday === currentMonday) {
    const current = el("span", "calendar-week-current", "Поточний тиждень");
    current.setAttribute("aria-current", "date");
    nav.append(current);
  } else {
    nav.append(link(calendarPath({ kind }), "Поточний тиждень"));
  }
  nav.append(link(calendarPath({ week: nextMonday, kind }), "Наступний тиждень"));
  toolbar.append(el("p", "calendar-week-range", api.formatWeekRangeUk(monday)));
  toolbar.append(nav);

  const filters = el("div", "calendar-week-filters");
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", "Вид події");
  const kinds = [["all", "Усі"], ...api.filterKindsToShow(items).map((value) => {
    const labels = {
      premiere: "Прем’єра",
      season_finale: "Фінал сезону",
      studio_announcement: "Анонс студії",
      game_release: "Реліз гри",
    };
    return [value, labels[value] || value];
  })];
  for (const [value, label] of kinds) {
    const selected = (kind || "all") === value;
    const button = el("button", selected ? "active" : "", label);
    button.type = "button";
    button.setAttribute("aria-pressed", selected ? "true" : "false");
    button.addEventListener("click", () => {
      const next = calendarPath({
        week: monday === currentMonday ? "" : monday,
        kind: value,
      });
      if (`${location.pathname}${location.search}` !== next) {
        history.pushState({}, "", next);
      }
      render();
    });
    filters.append(button);
  }
  toolbar.append(filters);
  return toolbar;
}

function renderFeed(items) {
  const list = el("ul", "stack");
  if (!items || items.length === 0) {
    list.append(el("li", "empty-line", "Стрічка «що вийшло» ще порожня."));
    return list;
  }
  for (const item of items) {
    const li = el("li", "feed-release");
    const release = renderReleaseCard(item);
    li.append(release);
    appendReleaseCredit(li, release, item);
    list.append(li);
    for (const company of item.companies || []) {
      const companyLi = el("li");
      const price = company.price;
      const priceText =
        price && price.close ? ` · ${formatNumber(price.close)} ${company.currency || ""}`.trim() : "";
      companyLi.append(
        link(companyPath(company.symbol), `${company.symbol} · ${company.name_en}${priceText}`),
      );
      list.append(companyLi);
      for (const headline of company.headlines || []) {
        const headlineLi = el("li");
        if (isHttpUrl(headline.url)) {
          const title = el("a", "headline", headline.headline);
          title.href = headline.url;
          title.rel = "noopener noreferrer";
          title.target = "_blank";
          headlineLi.append(title);
        } else {
          headlineLi.append(el("div", "", headline.headline));
        }
        const meta = el("div", "row-meta");
        meta.append(
          document.createTextNode(
            `${headline.source || ""} · ${formatOsloTime(headline.published_at)} · `,
          ),
        );
        meta.append(
          el("span", sentimentClass(headline.sentiment_score), sentimentLabel(headline.sentiment_score)),
        );
        headlineLi.append(meta);
        list.append(headlineLi);
      }
    }
  }
  return list;
}

async function renderCalendar(view) {
  const [status, calendar, feed] = await Promise.all([
    readJson("/api/v1/status"),
    readJson("/api/v1/calendar"),
    readJson("/api/v1/feed"),
  ]);
  setUpdated(status);
  const api = calendarWeekApi();
  const params = new URLSearchParams(location.search);
  const today = osloDate();
  const monday = api ? api.selectedWeekMonday(params.get("week"), today) : today;
  const requestedKind = params.get("kind");
  const kind = api && api.isStoredKind(requestedKind) ? requestedKind : "all";
  const storedItems = calendar.items || [];
  const calendarCard = card();
  calendarCard.classList.add("calendar-week-card-wrap");
  calendarCard.append(el("h1", "", "Календар"));
  if (!BASE && episodeSchedulePage) {
    calendarCard.append(episodeSchedulePage.navigation("calendar"));
  }
  if (storedItems.length === 0) {
    calendarCard.append(
      el(
        "p",
        "empty-line",
        "Збережених дат ще немає. Сайт дати не вигадує. Тут з’являться збережені прем’єри і фінали сезонів, а пізніше анонси студій і релізи ігор, якщо їх додадуть.",
      ),
    );
  }
  calendarCard.append(renderCalendarToolbar(monday, kind, storedItems));
  calendarCard.append(renderCalendarWeekBoard(storedItems, monday, kind));

  const feedItems = api ? api.pastEvents(feed.items || [], today) : feed.items || [];
  const feedCard = card("Що вийшло");
  feedCard.append(renderFeed(feedItems));
  view.append(calendarCard, feedCard);
}

async function renderFavorites(view) {
  const [status, favorites] = await Promise.all([
    readJson("/api/v1/status"),
    readJson("/api/v1/favorites"),
  ]);
  setUpdated(status);
  const layout = board("favorites-board");
  const intro = card();
  intro.append(el("h1", "", "Обране"));
  intro.append(el("p", "muted", "Позначки лишаються в цьому браузері. Акаунт не потрібен."));
  view.append(intro);

  const studiosCard = card("Студії");
  const studios = el("ul", "stack");
  studios.id = "favorite-studios";
  studiosCard.append(studios);
  layout.left.append(studiosCard);

  const gamesCard = card("Ігри");
  const games = el("ul", "stack");
  games.id = "favorite-games";
  gamesCard.append(games);
  layout.center.append(gamesCard);

  const companiesCard = card("Компанії");
  const companies = el("ul", "stack");
  companies.id = "favorite-companies";
  companiesCard.append(companies);
  layout.right.append(companiesCard);
  view.append(layout.wrap);
  const favoritesApi = window.MvsFavorites || window.MvsDemoFavorites;
  if (favoritesApi) {
    favoritesApi.mountFavorites(
      { studios: favorites.studios || [], games: favorites.games || [] },
      companyPath,
    );
  }
}

function titleDisplayName(payload) {
  const ukrainian = String(payload.name_uk || "").trim();
  const english = String(payload.name_en || "").trim();
  if (ukrainian && english && ukrainian !== english) {
    return ukrainian;
  }
  return ukrainian || english || "Тайтл";
}

function titleMetricLine(label, value, snapshotDate, emptyText) {
  if (value === null || value === undefined || value === "") {
    return el("p", "empty-line", emptyText);
  }
  const wrap = el("div", "title-metric");
  wrap.append(el("div", "", `${label} · ${formatTitleCount(value)}`));
  if (snapshotDate) {
    wrap.append(el("div", "muted", formatUkrainianDay(snapshotDate, { withYear: true })));
  }
  return wrap;
}

function titlePageApi() {
  return window.MvsTitlePage;
}

function paintTitleChart(chartCard, payload, popularity = chartCard.querySelector(".title-chart-supplement")) {
  paintTitleChartContent(chartCard, payload);
  if (popularity) {
    chartCard.append(popularity);
  }
}

function paintTitleChartContent(chartCard, payload) {
  const api = titlePageApi();
  const history = payload.history || [];
  destroyChart();
  state.chartItems = [];
  chartCard.replaceChildren(el("h2", "", "Збережена історія"));
  if (!api) {
    chartCard.append(el("p", "empty-line", "Збереженої історії ще немає."));
    return;
  }
  const metric = api.titleChartMetric(history, state.titleMetric);
  if (api.titleHasAnilistHistory(history)) {
    chartCard.append(
      metricToggle(metric, (next) => {
        state.titleMetric = next;
        paintTitleChart(chartCard, payload);
      }),
    );
  }
  const points = api.titleMetricPoints(history, metric);
  chartCard.append(el("p", "muted", api.titleHistoryCopy(history, metric)));
  if (!points.length) {
    return;
  }
  const notes = el("details", "title-details-disclosure title-chart-notes");
  notes.append(
    el("summary", "", "Про збережені дані"),
    el("p", "muted", api.titleSnapshotCaption(metric)),
  );
  if (points.length === 1) {
    const only = points[0];
    chartCard.append(
      el(
        "p",
        "title-metric",
        `${formatUkrainianDay(only.snapshot_date, { withYear: true })} · ${api.metricLabel(metric)} · ${formatTitleCount(only.value)}`,
      ),
      notes,
    );
    return;
  }
  const scaleNote = api.titleScaleNote(metric);
  if (scaleNote) {
    notes.append(el("p", "muted title-scale-note", scaleNote));
  }
  const host = el("div", "chart title-history-chart");
  chartCard.append(host);
  const series = api.titleChartSeries(history, metric);
  const yRange = (_u, _min, _max) => api.titleYRange(metric, points);
  const drawLine = () => {
    if (!host.isConnected) {
      return;
    }
    drawChart(host, series, "value", {
      ukrainianDates: true,
      countValues: true,
      yRange,
      showPoints: true,
    });
  };
  if (host.isConnected) {
    drawLine();
  } else {
    window.requestAnimationFrame(drawLine);
  }
  notes.append(
    el("p", "muted", "Лінія показує лише збережені дні. Пропущені дні не домальовуються."),
  );
  chartCard.append(notes);
}

function titleFeedRow(item, grouped = false) {
  const api = titlePageApi();
  const li = el("li", `title-feed-item title-feed-${item.kind}`);
  if (item.kind === "change") {
    li.append(
      el(
        "div",
        "",
        `${grouped ? "" : `${formatUkrainianDay(item.date, { withYear: true })} · `}${api.metricLabel(item.metric)} · ${formatTitleCount(item.from)} → ${formatTitleCount(item.to)}`,
      ),
    );
    return li;
  }
  if (item.kind === "appearance") {
    li.append(
      el(
        "div",
        "",
        `${grouped ? "" : `${formatUkrainianDay(item.date, { withYear: true })} · `}${api.metricLabel(item.metric)} · поява знімка · ${formatTitleCount(item.value)}`,
      ),
    );
    return li;
  }
  if (item.kind === "calendar") {
    li.append(
      el(
        "div",
        "",
        `${formatReleaseDate(item.event.event_date)} · ${calendarKindLabelUk(item.event)}`,
      ),
    );
    if (item.event.source_url && window.MvsSupplemental) {
      li.append(window.MvsSupplemental.credit(item.event));
    }
    return li;
  }
  const headline = headlineNode(item.headline);
  if (item.headline.attribution && item.headline.attribution.language) {
    headline.lang = item.headline.attribution.language;
  }
  li.append(headline);
  const when = item.headline.published_at ? formatOsloTime(item.headline.published_at) : "";
  const summary = animeNewsSummary(item.headline);
  if (summary) {
    li.append(summary);
  }
  const meta = el("div", "row-meta");
  meta.append(animeNewsAttribution(item.headline));
  if (when) {
    meta.append(document.createTextNode(` · ${when}`));
  }
  li.append(meta);
  return li;
}

function renderTitleFeed(payload, episodes = null) {
  const api = titlePageApi();
  const feedCard = card("Події");
  feedCard.classList.add("title-page-feed");
  const items = api ? api.titleFeedItems(payload) : [];
  if (!items.length && !episodes) {
    const emptyCopy = api
      ? api.titleEmptyFeedCopy()
      : "Збережених подій для цього тайтла ще немає.";
    feedCard.append(el("p", "empty-line", emptyCopy));
    return feedCard;
  }

  function feedList(entries, grouped = false) {
    const list = el("ul", "stack title-feed");
    for (const item of entries) {
      list.append(titleFeedRow(item, grouped));
    }
    return list;
  }

  function addSection(title, entries, limit) {
    if (!entries.length) {
      return;
    }
    const section = el("section", "title-feed-section");
    section.append(el("h3", "", title), feedList(entries.slice(0, limit)));
    if (entries.length > limit) {
      const more = el("details", "title-details-disclosure");
      more.append(
        el("summary", "", `Показати ще (${entries.length - limit})`),
        feedList(entries.slice(limit)),
      );
      section.append(more);
    }
    feedCard.append(section);
  }

  addSection("Новини", items.filter((item) => item.kind === "headline"), 3);
  addSection("Календар", items.filter((item) => item.kind === "calendar"), 3);
  if (episodes) {
    feedCard.append(episodes);
  }

  const days = new Map();
  for (const item of items) {
    if (item.kind === "change" || item.kind === "appearance") {
      if (!days.has(item.date)) {
        days.set(item.date, []);
      }
      days.get(item.date).push(item);
    }
  }
  if (days.size) {
    const section = el("section", "title-feed-section");
    section.append(el("h3", "", "Зміни показників"));
    const groups = [...days].map(([day, entries]) => {
      const group = el("div", "title-feed-day");
      group.append(
        el("div", "title-feed-date", formatUkrainianDay(day, { withYear: true })),
        feedList(entries, true),
      );
      return group;
    });
    const preview = 2;
    section.append(...groups.slice(0, preview));
    if (groups.length > preview) {
      const remaining = groups.slice(preview);
      const count = remaining.reduce(
        (total, group) => total + group.querySelectorAll(".title-feed-item").length,
        0,
      );
      const more = el("details", "title-details-disclosure");
      more.append(el("summary", "", `Показати ще (${count})`), ...remaining);
      section.append(more);
    }
    feedCard.append(section);
  }
  return feedCard;
}

async function renderTitlePage(view, titleId) {
  const status = await readJson("/api/v1/status").catch(() => null);
  setUpdated(status);
  cache.delete(`/api/v1/titles/${titleId}`);
  const payload = await readJson(`/api/v1/titles/${titleId}`, { allow404: true });
  if (!payload) {
    const missing = card();
    missing.append(el("h1", "", "Тайтл не знайдено"));
    missing.append(el("p", "muted", "Цього збереженого тайтла немає."));
    missing.append(link(sitePath("/"), "на тайтли"));
    view.append(missing);
    return;
  }

  state.titleMetric = "popularity";
  const name = titleDisplayName(payload);
  const layout = board("title-page-board");
  const hero = card();
  hero.classList.add("title-page-hero");
  hero.append(link(sitePath("/"), "на тайтли", "back-link"));
  const heading = el("div", "title-hero-heading");
  const title = el("h1", "", name);
  heading.append(title);
  if (window.MvsSupplemental && payload.supplemental) {
    const provenance = payload.supplemental.provenance || {};
    const displayedField =
      String(payload.name_uk || "").trim() ? "name_uk" : "name_en";
    for (const field of new Set([displayedField, "name_en"])) {
      const info = provenance[field];
      if (info && !["anilist", "local", "mikai"].includes(info.source)) {
        heading.append(window.MvsSupplemental.credit(info));
      }
    }
  }
  if (payload.name_en && payload.name_uk && payload.name_en !== payload.name_uk) {
    const english = el("p", "muted", payload.name_en);
    english.lang = "en";
    heading.append(english);
  } else {
    title.lang = "en";
  }

  const supplemental = window.MvsSupplemental;
  const japanese = supplemental ? supplemental.japaneseOverview(payload) : null;
  if (japanese && japanese.originalName && japanese.originalName !== name) {
    const original = el("p", "muted title-original-name", japanese.originalName);
    original.lang = "ja";
    heading.append(original);
  }

  const poster = el("div", "title-page-poster");
  if (isStoredPosterPath(payload.poster_url)) {
    const image = el("img");
    image.src = payload.poster_url;
    image.alt = name;
    image.addEventListener("error", () => {
      image.replaceWith(posterPlaceholder(name));
    });
    poster.append(image);
  } else {
    poster.append(posterPlaceholder(name));
  }

  const parts = window.MvsTitleDetails
    ? window.MvsTitleDetails.renderTitleDetailParts(
        payload.details,
        document,
        titlePath,
        (studioId) => sitePath(`/studios/${studioId}`),
      )
    : null;
  const summary = el("div", "title-hero-summary");
  if (parts && parts.summary) {
    summary.append(parts.summary);
  }
  const metrics = el("div", "title-hero-metrics");
  const values = el("div", "title-hero-metric-values");
  const hasValue = (value) => value !== null && value !== undefined && value !== "";
  values.append(
    titleMetricLine(
      "Популярність",
      payload.popularity,
      null,
      "Збереженої популярності ще немає.",
    ),
    titleMetricLine("У тренді", payload.trending, null, "Збереженого тренду ще немає."),
  );
  metrics.append(values);
  if (
    payload.snapshot_date &&
    (hasValue(payload.popularity) || hasValue(payload.trending))
  ) {
    metrics.append(
      el("div", "muted title-hero-date", formatUkrainianDay(payload.snapshot_date, { withYear: true })),
    );
  }
  summary.append(metrics);
  hero.append(poster, heading, summary);
  layout.center.append(hero);

  const mikai = supplemental ? supplemental.mikaiOverview(payload) : null;
  const overview = renderTitleOverview(parts, japanese, mikai);
  if (overview) {
    layout.center.append(overview);
  }

  const groups = supplemental
    ? supplemental.renderTitleGroups(payload)
    : { popularity: null, episodes: null, sources: null };

  const chartCard = card("Збережена історія");
  chartCard.classList.add("title-page-chart");
  layout.center.append(chartCard);
  layout.center.append(renderTitleFeed(payload, groups.episodes));

  const api = titlePageApi();
  if (api && api.titleShowsCompany(payload)) {
    const companyCard = card("Компанії");
    const list = el("ul", "stack");
    for (const company of payload.companies) {
      const li = el("li");
      li.append(link(companyPath(company.symbol), `${company.symbol} · ${company.name_en}`));
      list.append(li);
    }
    companyCard.append(list);
    layout.center.append(companyCard);
  }
  if (groups.sources) {
    layout.center.append(groups.sources);
  }

  view.append(layout.wrap);
  paintTitleChart(chartCard, payload, groups.popularity);
}

function renderTitleOverview(parts, japanese, mikai = null) {
  let overview = parts && parts.overview;
  const japaneseLines = japanese ? japanese.lines : [];
  const sources = [
    ...((parts && parts.sources) || []),
    ...((japanese && japanese.sources) || []),
  ].filter((source) => !mikai || source.source !== "mikai");
  if (!overview && !japaneseLines.length && !sources.length && !mikai) {
    return null;
  }
  if (!overview) {
    overview = card("Про тайтл");
    overview.classList.add("title-page-details");
  }
  if (japaneseLines.length) {
    const creators = el("dl", "title-overview-creators");
    for (const line of japaneseLines) {
      const row = el("div");
      const value = el("dd", "", line.values.join("、"));
      value.lang = line.lang;
      row.append(el("dt", "", line.label), value);
      creators.append(row);
    }
    const description = overview.querySelector(":scope > .title-details-description");
    if (description) {
      const next = description.nextElementSibling;
      const anchor = next && next.classList.contains("source-credit") ? next : description;
      anchor.after(creators);
    } else {
      overview.querySelector("h2").after(creators);
    }
  }
  if (mikai && mikai.teams) {
    const companies = overview.querySelector(":scope > .title-details-others");
    if (companies) {
      companies.before(mikai.teams);
    } else {
      overview.append(mikai.teams);
    }
  }
  if (sources.length || mikai) {
    const footer = el("p", "source-credit title-overview-sources");
    if (mikai) {
      footer.append(mikai.credit);
      if (sources.length) {
        footer.append(document.createTextNode(" · "));
      }
    }
    if (sources.length) {
      footer.append(document.createTextNode(sources.length === 1 ? "Джерело: " : "Джерела: "));
    }
    sources.forEach((source, index) => {
      if (index) {
        footer.append(document.createTextNode(", "));
      }
      let node = el("span", "", source.name);
      try {
        const url = new URL(source.url);
        if (url.protocol === "https:") {
          node = el("a", "", source.name);
          node.href = url.href;
          node.target = "_blank";
          node.rel = "noopener noreferrer";
        }
      } catch (_error) {
        // Keep the source name when its link is unavailable.
      }
      footer.append(node);
      if (source.license && source.licenseUrl) {
        footer.append(
          document.createTextNode(" ("),
          window.MvsSupplemental.externalLink(
            source.licenseUrl,
            source.source === "madb" ? "Умови використання" : source.license,
          ),
          document.createTextNode(")"),
        );
      }
    });
    overview.append(footer);
  }
  return overview;
}

async function renderStudioPage(view, studioId) {
  if (!window.MvsStudioPage) {
    await renderMissing(view);
    return;
  }
  const path = `/api/v1/studios/${studioId}`;
  cache.delete(path);
  const [status, studio] = await Promise.all([
    readJson("/api/v1/status").catch(() => null),
    studioId <= 2147483647 ? readJson(path, { allow404: true }) : Promise.resolve(null),
  ]);
  setUpdated(status);
  const page = new window.MvsStudioPage.StudioPage({
    element: el,
    link,
    card,
    titlePath,
    titleName: titleDisplayName,
    posterPath: isStoredPosterPath,
    homePath: sitePath("/"),
  });
  view.append(page.render(studio));
}

const RANKING_COLORS = ["#222262", "#8a4b08", "#1b7a3d", "#9b2c6f", "#0f5f7a"];

function rankingPageApi() {
  return window.MvsRankingPage || null;
}

function rankingToggle(metric, onChange) {
  const wrap = el("div", "tabs ranking-metrics");
  wrap.setAttribute("role", "group");
  wrap.setAttribute("aria-label", "Показник рейтингу");
  for (const [key, label] of [
    ["popularity", "Популярність"],
    ["trending", "У тренді"],
  ]) {
    const button = el("button", metric === key ? "active" : "", label);
    button.type = "button";
    button.setAttribute("aria-pressed", metric === key ? "true" : "false");
    button.addEventListener("click", () => onChange(key));
    wrap.append(button);
  }
  return wrap;
}

function rankingModeToggle(mode, onChange) {
  const wrap = el("div", "tabs ranking-modes");
  wrap.setAttribute("role", "group");
  wrap.setAttribute("aria-label", "Вигляд рейтингу");
  for (const [key, label] of [
    ["bars", "Смуги"],
    ["list", "Список"],
    ["line", "Лінія"],
  ]) {
    const button = el("button", mode === key ? "active" : "", label);
    button.type = "button";
    button.setAttribute("aria-pressed", mode === key ? "true" : "false");
    button.addEventListener("click", () => onChange(key));
    wrap.append(button);
  }
  return wrap;
}

function rankingPoster(item) {
  const box = el("div", "ranking-poster");
  if (rankingPageApi() && rankingPageApi().isStoredPosterPath(item.posterUrl)) {
    const image = el("img");
    image.src = item.posterUrl;
    image.alt = "";
    image.addEventListener("error", () => {
      image.replaceWith(posterPlaceholder(item.title));
    });
    box.append(image);
  } else {
    box.append(posterPlaceholder(item.title));
  }
  return box;
}

function rankingTitleNode(item) {
  const titleId = storedTitleId(item.titleId);
  const name = titleId
    ? link(titlePath(titleId), item.title, "ranking-title")
    : el("span", "ranking-title", item.title);
  name.lang = "en";
  return name;
}

function renderRankingRows(titles, metric, mode) {
  const api = rankingPageApi();
  const ranked = api.rankedTitles(titles, metric);
  const key = api.rankingMetric(metric);
  const max = ranked.reduce((best, item) => Math.max(best, Number(item[key]) || 0), 0);
  const list = el("ol", mode === "list" ? "ranking-list" : "ranking-bars");
  ranked.forEach((item, index) => {
    const row = el("li", "ranking-row");
    row.append(el("span", "rank-index", String(index + 1)));
    row.append(rankingPoster(item));
    const body = el("div", "ranking-body");
    body.append(rankingTitleNode(item));
    if (mode !== "list") {
      const value = Number(item[key]);
      const width = max > 0 && Number.isFinite(value) ? Math.max(2, (value / max) * 100) : 0;
      const track = el("div", "ranking-bar-track");
      const fill = el("div", "ranking-bar-fill");
      fill.style.width = `${width}%`;
      track.append(fill);
      body.append(track);
    }
    row.append(body);
    row.append(el("span", "ranking-value", formatTitleCount(item[key])));
    list.append(row);
  });
  return list;
}

function drawRankingChart(host, chartData) {
  destroyChart();
  host.replaceChildren();
  state.rankingChartData = chartData;
  state.chartItems = [];
  if (!window.uPlot || !chartData || !chartData.days.length || !chartData.series.length) {
    return;
  }
  const xs = chartData.days.map((day) => Date.parse(`${day}T00:00:00Z`) / 1000);
  const data = [xs, ...chartData.series.map((item) => item.values)];
  const includeYear = rangeCrossesYears(chartData.days.map((day) => ({ session_date: day })));
  state.chart = new uPlot(
    {
      width: chartWidth(host),
      height: 280,
      padding: [12, 40, 8, 4],
      legend: { show: false },
      cursor: { drag: { x: false, y: false } },
      spanGaps: false,
      scales: {
        x: {
          time: true,
          range: (_u, min, max) => [min, max],
        },
        y: {
          range: () => {
            const api = rankingPageApi();
            return api ? api.rankingYRange(state.rankingMetric, chartData) : [0, 1];
          },
        },
      },
      axes: [
        {
          stroke: "#6b6b6b",
          grid: { stroke: "#eeeeee" },
          splits: dateSplits,
          values: (_u, ticks) =>
            ticks.map((tick) => {
              const dayKey = new Date(tick * 1000).toISOString().slice(0, 10);
              return formatUkrainianDay(dayKey, { withYear: includeYear });
            }),
          alignTo: 1,
        },
        {
          stroke: "#6b6b6b",
          grid: { stroke: "#eeeeee" },
          size: 78,
          values: (_u, ticks) => ticks.map((tick) => formatTitleCount(tick)),
        },
      ],
      series: [
        {},
        ...chartData.series.map((_item, index) => ({
          stroke: RANKING_COLORS[index % RANKING_COLORS.length],
          width: 2,
          points: { show: true, size: 7 },
        })),
      ],
    },
    data,
    host,
  );
}

function rankingCompareCard(api, history, titles, metric, onChange) {
  const compareCard = card("Порівняння");
  compareCard.classList.add("ranking-compare");
  compareCard.append(el("p", "muted", api.emptyCompareCopy()));
  const selected = state.rankingCompare;
  const candidates = api.compareCandidates(history, titles, selected, metric);
  const pick = el("div", "ranking-compare-pick");
  const label = el("label");
  label.append(document.createTextNode("Тайтл"));
  const select = el("select");
  select.id = "ranking-compare-title";
  label.htmlFor = "ranking-compare-title";
  const blank = el("option", "", "Оберіть збережений тайтл");
  blank.value = "";
  select.append(blank);
  for (const item of candidates) {
    const option = el("option", "", item.title);
    option.value = api.titleKey(item.titleId, item.title);
    select.append(option);
  }
  label.append(select);
  const add = el("button", "", "Додати");
  add.type = "button";
  add.disabled = selected.length >= api.COMPARE_LIMIT || candidates.length === 0;
  add.addEventListener("click", () => {
    const chosen = candidates.find(
      (item) => api.titleKey(item.titleId, item.title) === select.value,
    );
    if (!chosen) {
      return;
    }
    state.rankingCompare = api.addCompareTitle(state.rankingCompare, chosen);
    onChange();
  });
  pick.append(label, add);
  compareCard.append(pick);
  if (selected.length >= api.COMPARE_LIMIT) {
    compareCard.append(el("p", "muted", api.compareLimitCopy()));
  }
  if (!selected.length) {
    return compareCard;
  }
  const chosenList = el("ul", "ranking-chosen");
  for (const item of selected) {
    const row = el("li");
    row.append(rankingTitleNode(item));
    const points = api.titleMetricPoints(history, item, metric);
    if (points.length === 1) {
      row.append(
        el(
          "span",
          "muted ranking-one-day",
          api.oneDayCompareCopy(
            item.title,
            formatUkrainianDay(points[0].snapshot_date, { withYear: true }),
            formatTitleCount(points[0].value),
            metric,
          ),
        ),
      );
    } else if (!points.length) {
      row.append(el("span", "empty-line", api.emptyCompareHistoryCopy()));
    } else {
      const latest = points[points.length - 1];
      row.append(
        el(
          "span",
          "muted",
          `${api.metricLabel(metric)} · ${formatTitleCount(latest.value)} · ${formatUkrainianDay(latest.snapshot_date, { withYear: true })}`,
        ),
      );
    }
    const remove = el("button", "", "Прибрати");
    remove.type = "button";
    remove.setAttribute("aria-label", `Прибрати ${item.title}`);
    remove.addEventListener("click", () => {
      state.rankingCompare = api.removeCompareTitle(state.rankingCompare, item);
      onChange();
    });
    row.append(remove);
    chosenList.append(row);
  }
  compareCard.append(chosenList);

  const chartData = api.compareChartData(history, selected, metric);
  if (chartData.series.length) {
    const legend = el("ul", "ranking-legend");
    chartData.series.forEach((item, index) => {
      const entry = el("li");
      const swatch = el("span", "ranking-swatch");
      swatch.style.background = RANKING_COLORS[index % RANKING_COLORS.length];
      entry.append(swatch);
      entry.append(rankingTitleNode(item.title));
      legend.append(entry);
    });
    compareCard.append(legend);
    const host = el("div", "chart ranking-line");
    compareCard.append(host);
    const drawLine = () => {
      if (!host.isConnected) {
        return;
      }
      drawRankingChart(host, chartData);
    };
    if (host.isConnected) {
      drawLine();
    } else {
      window.requestAnimationFrame(drawLine);
    }
    const scaleNote = api.rankingScaleNote(metric);
    if (scaleNote) {
      compareCard.append(el("p", "muted title-scale-note", scaleNote));
    }
    compareCard.append(el("p", "muted", api.missingDayCopy()));
  } else if (selected.length && chartData.oneDay.length === selected.length) {
    compareCard.append(
      el("p", "muted", "Збережено 1 день. Лінію зміни ще не можна намалювати."),
    );
  } else if (selected.length && !chartData.oneDay.length && !chartData.series.length) {
    compareCard.append(el("p", "empty-line", api.emptyCompareHistoryCopy()));
  }
  return compareCard;
}

async function renderRanking(view) {
  const api = rankingPageApi();
  const [status, mentions] = await Promise.all([
    readJson("/api/v1/status"),
    readJson("/api/v1/mentions"),
  ]);
  setUpdated(status);
  let mentionHistory = { items: [] };
  try {
    mentionHistory = (await readJson("/api/v1/mentions/history", { allow404: true })) || {
      items: [],
    };
  } catch (_error) {
    mentionHistory = { items: [] };
  }

  const page = el("div", "ranking-page");
  const intro = card();
  intro.classList.add("ranking-intro");
  intro.append(el("h1", "", "Рейтинг аніме"));
  const addPopularityLink = () => {
    if (!BASE) {
      const paragraph = el("p", "ranking-popularity-link");
      paragraph.append(
        link(sitePath("/popularity"), "Індекс популярності всіх збережених аніме"),
      );
      intro.append(paragraph);
    }
  };
  if (!api) {
    intro.append(el("p", "empty-line", "Знімків AniList ще немає."));
    addPopularityLink();
    page.append(intro);
    view.append(page);
    return;
  }

  const metric = api.rankingMetric(state.rankingMetric);
  state.rankingMetric = metric;
  mentionHistory = api.rankingHistory(mentionHistory, mentions);
  const titles = api.storedAnimeTitles(mentions, mentionHistory);
  const snapshotDate = api.latestSnapshotDate(mentions, mentionHistory);
  const latest = api.latestSnapshotTitles(titles, snapshotDate);
  const ranked = api.rankedTitles(latest, metric);
  const dayCount = api.snapshotDayCount(mentionHistory, mentions);
  const dateText = snapshotDate ? formatUkrainianDay(snapshotDate, { withYear: true }) : "";

  intro.append(el("p", "muted", api.rankingIntro(metric)));
  if (snapshotDate) {
    intro.append(el("p", "muted rank-caption", api.rankCaption(ranked.length, snapshotDate, dateText)));
  }
  addPopularityLink();
  page.append(intro);

  if (!snapshotDate || dayCount === 0) {
    const empty = card();
    empty.append(el("p", "empty-line", api.emptyRankingCopy()));
    page.append(empty);
    view.append(page);
    state.rankingChartData = null;
    return;
  }

  const paint = () => {
    destroyChart();
    view.replaceChildren();
    renderRanking(view);
  };

  const controls = card();
  controls.classList.add("ranking-controls");
  controls.append(
    rankingToggle(metric, (next) => {
      state.rankingMetric = next;
      paint();
    }),
  );
  controls.append(
    rankingModeToggle(state.rankingMode, (next) => {
      state.rankingMode = next;
      paint();
    }),
  );
  controls.append(el("p", "muted", api.historyCopy(dayCount, api.compareLineReady(mentionHistory, titles, metric), mentionHistory.truncated === true)));
  page.append(controls);

  const rankingCard = card(api.metricLabel(metric));
  rankingCard.classList.add("ranking-results");
  if (!ranked.length) {
    rankingCard.append(el("p", "empty-line", api.emptyMetricCopy(metric)));
  } else if (state.rankingMode === "line") {
    rankingCard.append(
      el("p", "muted", "Лінія порівнює обрані збережені тайтли за збереженими днями."),
    );
    rankingCard.append(renderRankingRows(latest, metric, "list"));
  } else {
    rankingCard.append(renderRankingRows(latest, metric, state.rankingMode));
  }
  page.append(rankingCard);
  page.append(rankingCompareCard(api, mentionHistory, titles, metric, paint));
  view.append(page);
}

async function renderMissing(view) {
  const status = await readJson("/api/v1/status").catch(() => null);
  setUpdated(status);
  const section = card();
  section.append(el("h1", "", "Екран не знайдено"));
  section.append(link(sitePath("/"), "на тайтли"));
  view.append(section);
}

const episodeSchedulePage = !BASE && window.MvsEpisodeSchedule
  ? new window.MvsEpisodeSchedule.EpisodeSchedulePage({
      week: calendarWeekApi(),
      link: (path, text) => link(sitePath(path), text),
      titleId: storedTitleId,
      titlePath,
      poster: (item) => releasePoster(item),
      readStatus: () => readJson("/api/v1/status"),
      setUpdated,
      formatTime: formatOsloTime,
    })
  : null;

const popularityPage = !BASE && window.MvsPopularity
  ? new window.MvsPopularity.PopularityPage({
      readStatus: () => readJson("/api/v1/status"),
      setUpdated,
    })
  : null;

let renderSequence = 0;
let interestChanges = null;

async function render() {
  renderSequence += 1;
  const currentRender = renderSequence;
  const route = parseRoute(location.pathname);
  if (episodeSchedulePage) {
    episodeSchedulePage.stop();
  }
  if (popularityPage) {
    popularityPage.stop();
  }
  if (interestChanges) {
    interestChanges.destroy();
    interestChanges = null;
  }
  state.routeName = route.name;
  markNav(route.nav);
  const view = document.getElementById("view");
  placeStatusBar(route.name === "today");
  destroyChart();
  state.marketHistory = null;
  state.chartItems = [];
  view.replaceChildren(el("p", "muted", "Завантаження…"));
  try {
    view.replaceChildren();
    if (route.name === "today") {
      await renderToday(view, currentRender);
      if (currentRender !== renderSequence) return;
    } else if (route.name === "interest") {
      await renderInterestPage(view, currentRender);
      if (currentRender !== renderSequence) return;
    } else if (route.name === "ranking") {
      await renderRanking(view);
    } else if (route.name === "popularity") {
      await popularityPage.render(view);
      if (currentRender !== renderSequence) {
        return;
      }
    } else if (route.name === "prices") {
      await renderPrices(view);
    } else if (route.name === "company") {
      await renderCompany(view, route.symbol);
    } else if (route.name === "title") {
      await renderTitlePage(view, route.titleId);
    } else if (route.name === "studio") {
      await renderStudioPage(view, route.studioId);
    } else if (route.name === "news") {
      applyNewsTabFromLocation();
      await renderNews(view);
    } else if (route.name === "melodicvoice") {
      await renderMelodicVoiceStory(view, route.storyId);
    } else if (route.name === "calendar") {
      await renderCalendar(view);
    } else if (route.name === "episodes") {
      await episodeSchedulePage.render(view);
    } else if (route.name === "favorites") {
      await renderFavorites(view);
    } else {
      await renderMissing(view);
    }
    view.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  } catch (_error) {
    if ((route.name === "today" || route.name === "interest") && currentRender !== renderSequence) {
      return;
    }
    view.replaceChildren(el("p", "muted", "Дані зараз недоступні."));
  }
}

function onClick(event) {
  const target = event.target.closest("a[data-link]");
  if (!target) {
    return;
  }
  const url = new URL(target.href, location.origin);
  const onDemo = url.pathname === "/demo" || url.pathname.startsWith("/demo/");
  if (url.origin !== location.origin) {
    return;
  }
  if (BASE) {
    if (!onDemo) {
      return;
    }
  } else if (onDemo || url.pathname.startsWith("/api/") || url.pathname.startsWith("/admin")) {
    return;
  }
  if (target.dataset.newsTab && NEWS_TABS.includes(target.dataset.newsTab)) {
    state.newsTab = target.dataset.newsTab;
  }
  event.preventDefault();
  const next = `${url.pathname}${url.search}`;
  if (next !== `${location.pathname}${location.search}`) {
    history.pushState({}, "", next);
  }
  render();
}

document.addEventListener("click", onClick);
window.addEventListener("popstate", render);

let resizeTimer = 0;
let lastWideScreen = isWideScreen();
window.addEventListener("resize", () => {
  window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(() => {
    const wide = isWideScreen();
    if (state.routeName === "news" && wide !== lastWideScreen) {
      lastWideScreen = wide;
      render();
      return;
    }
    lastWideScreen = wide;
    if (state.routeName === "ranking" && state.rankingChartData) {
      const rankingHost = document.querySelector(".ranking-line");
      if (rankingHost) {
        drawRankingChart(rankingHost, state.rankingChartData);
      }
      return;
    }
    if (state.marketHistory && state.marketHistory.root.isConnected) {
      state.marketHistory.draw();
      return;
    }
    const host = document.querySelector(".chart");
    if (host && state.chartItems.length) {
      drawChart(host, state.chartItems, state.chartKey, state.chartOptions || {});
    }
  }, 120);
});

// Keep offsets in step with the header when its menu wraps.
const siteHeader = document.querySelector(".site-header");
if (siteHeader && window.ResizeObserver) {
  new ResizeObserver(() => {
    document.documentElement.style.setProperty("--header-h", `${siteHeader.offsetHeight}px`);
  }).observe(siteHeader);
}

render();

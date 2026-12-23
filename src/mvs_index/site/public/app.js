const REFRESH_MS = 30000;
const FIRST_VIEW = 8;
const OSLO = "Europe/Oslo";

const state = {
  newsExpanded: false,
  mentionsExpanded: false,
  openSymbol: null,
  indexChart: null,
  tickerChart: null,
  indexHistory: [],
  tickerHistory: [],
  loaded: false,
};

function formatNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return number.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

function formatVolume(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return number.toLocaleString("en-US", { maximumFractionDigits: 0 });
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

function formatOsloTime(value) {
  if (!value) {
    return "";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return `${parsed.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
    timeZone: OSLO,
  })} Oslo`;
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
    return "AniList trending";
  }
  if (source === "anilist_popularity") {
    return "AniList popularity";
  }
  if (source === "steam") {
    return "Steam players";
  }
  return source;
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

function emptyItem(text) {
  const li = document.createElement("li");
  li.className = "empty";
  li.textContent = text;
  return li;
}

function sentimentClass(score) {
  const number = Number(score);
  if (!Number.isFinite(number) || number === 0) {
    return "sentiment-neu";
  }
  return number > 0 ? "sentiment-pos" : "sentiment-neg";
}

function destroyChart(chart) {
  if (chart) {
    chart.destroy();
  }
  return null;
}

function chartWidth(host) {
  const measured = Math.floor(host.getBoundingClientRect().width || host.clientWidth || 0);
  return Math.max(measured, 1);
}

function dateSplits(u) {
  const data = u.data[0] || [];
  if (data.length === 0) {
    return [];
  }
  const slots = chartWidth(u.root) < 480 ? 3 : 6;
  const lastIndex = data.length - 1;
  const splits = [];
  for (let i = 0; i < slots; i += 1) {
    const index = Math.round((i * lastIndex) / (slots - 1));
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
    const value = Number(item[valueKey]);
    if (!Number.isFinite(stamp) || !Number.isFinite(value)) {
      continue;
    }
    xs.push(stamp);
    ys.push(value);
  }
  return [xs, ys];
}

function drawChart(target, items, valueKey, existing) {
  const host = document.getElementById(target);
  host.replaceChildren();
  const next = destroyChart(existing);
  if (!window.uPlot || !items || items.length === 0) {
    return next;
  }
  const data = seriesFrom(items, valueKey);
  if (data[0].length === 0) {
    return next;
  }
  const width = chartWidth(host);
  return new uPlot(
    {
      width,
      height: 240,
      padding: [12, 40, 8, 4],
      legend: { show: false },
      cursor: { drag: { x: false, y: false } },
      scales: {
        x: {
          time: true,
          range: (_u, min, max) => [min, max],
        },
      },
      axes: [
        {
          stroke: "#6b6b6b",
          grid: { stroke: "#eeeeee" },
          splits: dateSplits,
          values: (_u, ticks) =>
            ticks.map((tick) =>
              new Date(tick * 1000).toLocaleDateString("en-GB", {
                day: "numeric",
                month: "short",
                timeZone: "UTC",
              }),
            ),
          alignTo: 1,
        },
        { stroke: "#6b6b6b", grid: { stroke: "#eeeeee" } },
      ],
      series: [{}, { stroke: "#222262", width: 2, fill: "rgba(34,34,98,0.08)" }],
    },
    data,
    host,
  );
}

function renderFx(fx) {
  const host = document.getElementById("fx");
  host.replaceChildren();
  for (const [label, quote] of [
    ["USD/JPY", fx.usd_jpy],
    ["USD/UAH", fx.usd_uah],
  ]) {
    const chip = document.createElement("div");
    chip.className = "fx-chip";
    const title = document.createElement("span");
    title.textContent = label;
    const value = document.createElement("strong");
    if (!quote) {
      value.textContent = "unavailable";
      chip.append(title, value);
    } else {
      value.textContent = formatNumber(quote.rate);
      const meta = document.createElement("span");
      meta.className = "row-meta";
      const dateLabel = quote.stale
        ? `rate date ${formatSessionDate(quote.rate_date)}`
        : formatSessionDate(quote.rate_date);
      meta.textContent = dateLabel;
      chip.append(title, value, meta);
    }
    host.append(chip);
  }
}

function renderIndex(index, history) {
  const summary = document.getElementById("index-summary");
  const empty = document.getElementById("index-empty");
  const chartHost = document.getElementById("index-chart");
  if (!index || index.value === null || index.value === undefined) {
    summary.textContent = "No stored index value yet.";
  } else {
    const change = formatChange(index.day_change);
    const session = index.session_date ? ` · session ${formatSessionDate(index.session_date)}` : "";
    summary.replaceChildren();
    summary.append(
      document.createTextNode(`${formatNumber(index.value)} ${index.currency || ""}${session} · day `),
    );
    const delta = document.createElement("span");
    delta.className = `delta ${changeClass(index.day_change)}`.trim();
    delta.textContent = change;
    summary.append(delta);
  }
  const items = (history && history.items) || [];
  state.indexHistory = items;
  if (items.length === 0) {
    empty.hidden = false;
    chartHost.hidden = true;
    state.indexChart = destroyChart(state.indexChart);
    return;
  }
  empty.hidden = true;
  chartHost.hidden = false;
  state.indexChart = drawChart("index-chart", items, "value", state.indexChart);
}

function renderPrices(items) {
  const listEl = document.getElementById("tickers");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    listEl.append(emptyItem("No tickers yet."));
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "price-card";
    button.dataset.symbol = item.symbol;
    const symbol = document.createElement("span");
    symbol.className = "symbol";
    symbol.textContent = `${item.symbol} · ${item.name_en}`;
    const price = document.createElement("span");
    if (item.close && item.session_date) {
      price.textContent = `${formatNumber(item.close)} ${item.currency} · ${formatSessionDate(item.session_date)}`;
    } else {
      price.textContent = "Price not stored yet";
    }
    const change = document.createElement("span");
    change.className = `change ${changeClass(item.day_change)}`.trim();
    change.textContent =
      item.day_change === null || item.day_change === undefined
        ? "Day change n/a"
        : `Day ${formatChange(item.day_change)}`;
    button.append(symbol, price, change);
    button.addEventListener("click", () => openTickerChart(item.symbol, item.name_en));
    li.append(button);
    listEl.append(li);
  }
}

async function openTickerChart(symbol, name) {
  state.openSymbol = symbol;
  const panel = document.getElementById("ticker-chart-panel");
  const title = document.getElementById("ticker-chart-title");
  const empty = document.getElementById("ticker-chart-empty");
  const chartHost = document.getElementById("ticker-chart");
  panel.hidden = false;
  title.textContent = `${symbol} · ${name}`;
  try {
    const response = await fetch(`/api/v1/prices/history?symbol=${encodeURIComponent(symbol)}`);
    if (!response.ok) {
      throw new Error("unavailable");
    }
    const payload = await response.json();
    const items = payload.items || [];
    state.tickerHistory = items;
    if (items.length === 0) {
      empty.hidden = false;
      chartHost.hidden = true;
      state.tickerChart = destroyChart(state.tickerChart);
      return;
    }
    empty.hidden = true;
    chartHost.hidden = false;
    state.tickerChart = drawChart("ticker-chart", items, "close", state.tickerChart);
  } catch (_error) {
    empty.hidden = false;
    empty.textContent = "Stored closes are unavailable.";
    chartHost.hidden = true;
    state.tickerChart = destroyChart(state.tickerChart);
  }
}

function closeTickerChart() {
  state.openSymbol = null;
  state.tickerHistory = [];
  document.getElementById("ticker-chart-panel").hidden = true;
  state.tickerChart = destroyChart(state.tickerChart);
}

function redrawCharts() {
  if (state.indexHistory.length > 0) {
    const host = document.getElementById("index-chart");
    if (!host.hidden) {
      state.indexChart = drawChart("index-chart", state.indexHistory, "value", state.indexChart);
    }
  }
  if (state.openSymbol && state.tickerHistory.length > 0) {
    state.tickerChart = drawChart("ticker-chart", state.tickerHistory, "close", state.tickerChart);
  }
}

function renderFacts(items) {
  const listEl = document.getElementById("facts");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    listEl.append(emptyItem("No facts stored yet."));
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const title = document.createElement("div");
    title.className = "row-title";
    title.textContent = `${item.symbol} · ${item.name_en}`;
    li.append(title);
    if (!item.session_date) {
      const meta = document.createElement("div");
      meta.className = "row-meta";
      meta.textContent = "Facts not stored yet";
      li.append(meta);
      listEl.append(li);
      continue;
    }
    const metrics = document.createElement("dl");
    metrics.className = "fact-grid";
    const fields = [
      ["Day", formatChange(item.day_change), changeClass(item.day_change)],
      ["Period", formatChange(item.period_change), changeClass(item.period_change)],
      [
        "Volume",
        item.volume === null || item.volume === undefined ? "n/a" : formatVolume(item.volume),
        "",
      ],
      [
        "Sentiment",
        item.news_sentiment === null || item.news_sentiment === undefined
          ? "n/a"
          : formatNumber(item.news_sentiment),
        sentimentClass(item.news_sentiment),
      ],
      ["Vs index", formatChange(item.vs_index), changeClass(item.vs_index)],
    ];
    for (const [label, value, tone] of fields) {
      const wrap = document.createElement("div");
      const dt = document.createElement("dt");
      dt.textContent = label;
      const dd = document.createElement("dd");
      dd.className = tone;
      dd.textContent = value;
      wrap.append(dt, dd);
      metrics.append(wrap);
    }
    const meta = document.createElement("div");
    meta.className = "row-meta";
    meta.textContent = `session ${formatSessionDate(item.session_date)}`;
    li.append(metrics, meta);
    listEl.append(li);
  }
}

function renderTrends(items) {
  const listEl = document.getElementById("trends");
  const note = document.getElementById("trends-note");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    note.hidden = true;
    listEl.append(emptyItem("No mention trends stored yet."));
    return;
  }
  const shortCount = items.filter((item) => item.history_status === "short").length;
  if (shortCount === items.length) {
    note.hidden = false;
    note.textContent = "Mention history is still short.";
  } else if (shortCount > 0) {
    note.hidden = false;
    note.textContent = "Some mention history is still short.";
  } else {
    note.hidden = true;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const name = item.subject_kind === "title" ? item.title : item.symbol;
    const title = document.createElement("div");
    title.className = "row-title";
    title.textContent = name || item.symbol || "Untitled";
    const meta = document.createElement("div");
    meta.className = "row-meta";
    if (item.history_status === "short") {
      meta.textContent = `${mentionLabel(item.source)} · ${formatSessionDate(item.as_of_date)}`;
    } else {
      const price =
        item.price_change === null || item.price_change === undefined
          ? "price n/a"
          : `price ${formatChange(item.price_change)}`;
      meta.textContent = `${mentionLabel(item.source)} · mentions ${formatChange(item.mention_change)} · ${price} · ${formatSessionDate(item.as_of_date)}`;
    }
    li.append(title, meta);
    listEl.append(li);
  }
}

function renderDemo(items, disclaimer) {
  const listEl = document.getElementById("demo");
  const note = document.getElementById("demo-note");
  const label = document.getElementById("demo-label");
  listEl.replaceChildren();
  if (label && disclaimer) {
    label.textContent = disclaimer;
  }
  if (!items || items.length === 0) {
    note.hidden = true;
    listEl.append(emptyItem("No demo forecast stored yet."));
    return;
  }
  const notes = [...new Set(items.map((item) => item.history_note).filter(Boolean))];
  if (notes.length === 1) {
    note.hidden = false;
    note.textContent = notes[0];
  } else if (notes.length > 1) {
    note.hidden = false;
    note.textContent = notes.join(" ");
  } else {
    note.hidden = true;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const title = document.createElement("div");
    title.className = `row-title ${item.direction === "up" ? "up" : item.direction === "down" ? "down" : ""}`.trim();
    title.textContent = `${item.symbol} · ${item.direction}`;
    const meta = document.createElement("div");
    meta.className = "row-meta";
    const outcome = item.outcome ? ` · later result ${item.outcome}` : "";
    meta.textContent = `${item.rule_version} · horizon ${formatSessionDate(item.horizon_end)}${outcome}`;
    li.append(title, meta);
    listEl.append(li);
  }
}

function calendarKindLabel(item) {
  if (item.kind_label) {
    return item.kind_label;
  }
  return item.kind;
}

function renderCalendar(items) {
  const listEl = document.getElementById("calendar-list");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    listEl.append(emptyItem("No calendar events yet."));
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const related = [];
    if (item.related_title) {
      related.push(item.related_title);
    }
    if (item.symbol) {
      related.push(item.symbol);
    }
    const relatedText = related.length ? ` · ${related.join(" · ")}` : "";
    li.textContent = `${formatSessionDate(item.event_date)} · ${calendarKindLabel(item)} · ${item.title_en}${relatedText}`;
    listEl.append(li);
  }
}

function linkedNames(items) {
  if (!items || items.length === 0) {
    return "";
  }
  return items.map((item) => item.name_en).join(", ");
}

function renderCompanies(items) {
  const listEl = document.getElementById("companies");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    listEl.append(emptyItem("No company cards yet."));
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    li.className = "company-card";
    const title = document.createElement("div");
    title.className = "row-title";
    title.textContent = `${item.symbol} · ${item.name_en}`;
    const meta = document.createElement("div");
    meta.className = "row-meta";
    const titles = linkedNames(item.titles);
    const studios = linkedNames(item.studios);
    if (!titles && !studios) {
      meta.textContent = "No linked titles or studios.";
    } else {
      meta.textContent = `titles: ${titles || "none"} · studios: ${studios || "none"}`;
    }
    li.append(title, meta);
    listEl.append(li);
  }
}

function feedEventLine(item) {
  const related = [];
  if (item.related_title) {
    related.push(item.related_title);
  }
  if (item.symbol) {
    related.push(item.symbol);
  }
  const relatedText = related.length ? ` · ${related.join(" · ")}` : "";
  return `${formatSessionDate(item.event_date)} · ${calendarKindLabel(item)} · ${item.title_en}${relatedText}`;
}

function feedCompanyLine(company) {
  if (company.price && company.price.close && company.price.session_date) {
    return `${company.symbol} · ${company.name_en} · ${formatNumber(company.price.close)} ${company.currency} · session ${formatSessionDate(company.price.session_date)}`;
  }
  return `${company.symbol} · ${company.name_en} · price not stored for this date`;
}

function appendFeedHeadline(listEl, item, symbol) {
  const li = document.createElement("li");
  const meta = document.createElement("div");
  meta.className = "row-meta";
  meta.textContent = `${symbol} · ${item.source} · ${formatOsloTime(item.published_at)}`;
  if (isHttpUrl(item.url)) {
    const link = document.createElement("a");
    link.href = item.url;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    link.textContent = item.headline;
    li.append(link, meta);
  } else {
    li.textContent = item.headline;
    li.append(meta);
  }
  listEl.append(li);
}

function renderFeed(items) {
  const listEl = document.getElementById("feed");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    listEl.append(emptyItem("Nothing has come out on the calendar yet."));
    return;
  }
  for (const item of items) {
    const eventLi = document.createElement("li");
    eventLi.textContent = feedEventLine(item);
    listEl.append(eventLi);
    for (const company of item.companies || []) {
      const companyLi = document.createElement("li");
      companyLi.textContent = feedCompanyLine(company);
      listEl.append(companyLi);
      for (const headline of company.headlines || []) {
        appendFeedHeadline(listEl, headline, company.symbol);
      }
    }
  }
}

function renderNews(items) {
  const listEl = document.getElementById("news-list");
  const more = document.getElementById("news-more");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    more.hidden = true;
    listEl.append(emptyItem("No headlines stored yet."));
    return;
  }
  const visible = state.newsExpanded ? items : items.slice(0, FIRST_VIEW);
  for (const item of visible) {
    const li = document.createElement("li");
    const meta = document.createElement("div");
    meta.className = "row-meta";
    const score =
      item.sentiment_score === null || item.sentiment_score === undefined
        ? "sentiment n/a"
        : `sentiment ${formatNumber(item.sentiment_score)}`;
    meta.innerHTML = "";
    meta.append(
      document.createTextNode(`${item.symbol} · ${item.source} · ${formatOsloTime(item.published_at)} · `),
    );
    const sentiment = document.createElement("span");
    sentiment.className = sentimentClass(item.sentiment_score);
    sentiment.textContent = score;
    meta.append(sentiment);
    if (isHttpUrl(item.url)) {
      const link = document.createElement("a");
      link.href = item.url;
      link.rel = "noopener noreferrer";
      link.target = "_blank";
      link.textContent = item.headline;
      li.append(link, meta);
    } else {
      const title = document.createElement("div");
      title.className = "row-title";
      title.textContent = item.headline;
      li.append(title, meta);
    }
    listEl.append(li);
  }
  more.hidden = items.length <= FIRST_VIEW;
  more.textContent = state.newsExpanded ? "Show fewer news" : "Show more news";
}

function renderMentions(items) {
  const listEl = document.getElementById("mentions");
  const more = document.getElementById("mentions-more");
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    more.hidden = true;
    listEl.append(emptyItem("No mention snapshots stored yet."));
    return;
  }
  const visible = state.mentionsExpanded ? items : items.slice(0, FIRST_VIEW);
  for (const item of visible) {
    const li = document.createElement("li");
    const title = document.createElement("div");
    title.className = "row-title";
    title.textContent = item.title;
    const meta = document.createElement("div");
    meta.className = "row-meta";
    meta.textContent = `${mentionLabel(item.source)} · ${formatNumber(item.value)} · ${formatSessionDate(item.snapshot_date)}`;
    li.append(title, meta);
    listEl.append(li);
  }
  more.hidden = items.length <= FIRST_VIEW;
  more.textContent = state.mentionsExpanded ? "Show fewer mentions" : "Show more mentions";
}

function renderStatus(status) {
  const statusEl = document.getElementById("status");
  const updatedEl = document.getElementById("updated");
  statusEl.textContent = status.worker_last_seen
    ? `Worker last seen ${formatOsloTime(status.worker_last_seen)}`
    : "Worker has not reported yet.";
  updatedEl.textContent = `Last updated ${formatOsloTime(new Date().toISOString())}`;
}

async function load() {
  const statusEl = document.getElementById("status");
  try {
    const [
      statusResponse,
      pricesResponse,
      fxResponse,
      newsResponse,
      mentionsResponse,
      factsResponse,
      trendsResponse,
      demoResponse,
      calendarResponse,
      feedResponse,
      companiesResponse,
      favoritesResponse,
      indexResponse,
      indexHistoryResponse,
    ] = await Promise.all([
      fetch("/api/v1/status"),
      fetch("/api/v1/prices"),
      fetch("/api/v1/fx"),
      fetch("/api/v1/news"),
      fetch("/api/v1/mentions"),
      fetch("/api/v1/facts"),
      fetch("/api/v1/trends"),
      fetch("/api/v1/demo"),
      fetch("/api/v1/calendar"),
      fetch("/api/v1/feed"),
      fetch("/api/v1/companies"),
      fetch("/api/v1/favorites"),
      fetch("/api/v1/index"),
      fetch("/api/v1/index/history"),
    ]);
    if (
      !statusResponse.ok ||
      !pricesResponse.ok ||
      !fxResponse.ok ||
      !newsResponse.ok ||
      !mentionsResponse.ok ||
      !factsResponse.ok ||
      !trendsResponse.ok ||
      !demoResponse.ok ||
      !calendarResponse.ok ||
      !feedResponse.ok ||
      !companiesResponse.ok ||
      !favoritesResponse.ok ||
      !indexResponse.ok ||
      !indexHistoryResponse.ok
    ) {
      throw new Error("unavailable");
    }
    const status = await statusResponse.json();
    const prices = await pricesResponse.json();
    const fx = await fxResponse.json();
    const news = await newsResponse.json();
    const mentions = await mentionsResponse.json();
    const facts = await factsResponse.json();
    const trends = await trendsResponse.json();
    const demo = await demoResponse.json();
    const calendar = await calendarResponse.json();
    const feed = await feedResponse.json();
    const companies = await companiesResponse.json();
    const favorites = await favoritesResponse.json();
    const index = await indexResponse.json();
    const indexHistory = await indexHistoryResponse.json();
    renderStatus(status);
    renderFx(fx);
    renderIndex(index, indexHistory);
    renderPrices(prices.items || []);
    renderFacts(facts.items || []);
    renderTrends(trends.items || []);
    renderDemo(demo.items || [], demo.disclaimer);
    renderCalendar(calendar.items || []);
    renderFeed(feed.items || []);
    renderCompanies(companies.items || []);
    if (window.MvsFavorites) {
      window.MvsFavorites.mountFavorites({
        studios: favorites.studios || [],
        games: favorites.games || [],
      });
    }
    renderNews(news.items || []);
    renderMentions(mentions.items || []);
    if (state.openSymbol) {
      const open = (prices.items || []).find((item) => item.symbol === state.openSymbol);
      await openTickerChart(state.openSymbol, open ? open.name_en : state.openSymbol);
    }
    state.loaded = true;
  } catch (_error) {
    if (!state.loaded) {
      statusEl.textContent = "Data is unavailable.";
      document.getElementById("fx").textContent = "";
    } else {
      document.getElementById("updated").textContent = "Last refresh did not complete. Showing the previous load.";
    }
  }
}

document.getElementById("ticker-chart-close").addEventListener("click", closeTickerChart);
document.getElementById("news-more").addEventListener("click", () => {
  state.newsExpanded = !state.newsExpanded;
  load();
});
document.getElementById("mentions-more").addEventListener("click", () => {
  state.mentionsExpanded = !state.mentionsExpanded;
  load();
});

let resizeTimer = 0;
window.addEventListener("resize", () => {
  window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(redrawCharts, 120);
});

load();
setInterval(load, REFRESH_MS);

function formatNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return number.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

function formatFx(label, quote) {
  if (!quote) {
    return `${label}: unavailable`;
  }
  const dateLabel = quote.stale ? `rate date ${quote.rate_date}` : quote.rate_date;
  return `${label} ${formatNumber(quote.rate)} (${dateLabel})`;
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

function renderFacts(listEl, items) {
  listEl.replaceChildren();
  for (const item of items) {
    const li = document.createElement("li");
    if (!item.session_date) {
      li.textContent = `${item.symbol} · facts not stored yet`;
      listEl.append(li);
      continue;
    }
    const sentiment =
      item.news_sentiment === null || item.news_sentiment === undefined
        ? "sentiment n/a"
        : `sentiment ${formatNumber(item.news_sentiment)}`;
    const volume =
      item.volume === null || item.volume === undefined
        ? "volume n/a"
        : `volume ${formatNumber(item.volume)}`;
    li.textContent = `${item.symbol} · day ${formatChange(item.day_change)} · period ${formatChange(item.period_change)} · ${volume} · ${sentiment} · vs index ${formatChange(item.vs_index)} · session ${item.session_date}`;
    listEl.append(li);
  }
}

function renderTrends(listEl, items) {
  listEl.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "Data is still short.";
    listEl.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const name = item.subject_kind === "title" ? item.title : item.symbol;
    if (item.history_status === "short") {
      li.textContent = `${name} · ${item.source} · Data is still short.`;
    } else {
      const price =
        item.price_change === null || item.price_change === undefined
          ? "price n/a"
          : `price ${formatChange(item.price_change)}`;
      li.textContent = `${name} · ${item.source} · mentions ${formatChange(item.mention_change)} · ${price} · ${item.as_of_date}`;
    }
    listEl.append(li);
  }
}

function renderDemo(listEl, items, disclaimer) {
  listEl.replaceChildren();
  const label = document.getElementById("demo-label");
  if (label && disclaimer) {
    label.textContent = disclaimer;
  }
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "Data is still short.";
    listEl.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const note = item.history_note ? ` · ${item.history_note}` : "";
    const outcome = item.outcome ? ` · later result ${item.outcome}` : "";
    li.textContent = `${item.symbol} · ${item.direction} · ${item.rule_version} · horizon ${item.horizon_end}${note}${outcome}`;
    listEl.append(li);
  }
}

function renderMentions(listEl, items) {
  listEl.replaceChildren();
  for (const item of items) {
    const li = document.createElement("li");
    li.textContent = `${item.title} · ${mentionLabel(item.source)} · ${formatNumber(item.value)} · ${item.snapshot_date}`;
    listEl.append(li);
  }
}

function calendarKindLabel(item) {
  if (item.kind_label) {
    return item.kind_label;
  }
  return item.kind;
}

function renderCalendar(listEl, items) {
  listEl.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No calendar events yet.";
    listEl.append(li);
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
    li.textContent = `${item.event_date} · ${calendarKindLabel(item)} · ${item.title_en}${relatedText}`;
    listEl.append(li);
  }
}

function linkedNames(items) {
  if (!items || items.length === 0) {
    return "";
  }
  return items.map((item) => item.name_en).join(", ");
}

function renderCompanies(listEl, items) {
  listEl.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No company cards yet.";
    listEl.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const titles = linkedNames(item.titles);
    const studios = linkedNames(item.studios);
    if (!titles && !studios) {
      li.textContent = `${item.symbol} · ${item.name_en} · No linked titles or studios.`;
    } else {
      const titleText = titles || "none";
      const studioText = studios || "none";
      li.textContent = `${item.symbol} · ${item.name_en} · titles: ${titleText} · studios: ${studioText}`;
    }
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
  return `${item.event_date} · ${calendarKindLabel(item)} · ${item.title_en}${relatedText}`;
}

function feedCompanyLine(company) {
  if (company.price && company.price.close && company.price.session_date) {
    return `${company.symbol} · ${company.name_en} · ${formatNumber(company.price.close)} ${company.currency} · session ${company.price.session_date}`;
  }
  return `${company.symbol} · ${company.name_en} · price not stored for this date`;
}

function appendFeedHeadline(listEl, item, symbol) {
  const li = document.createElement("li");
  const meta = `${symbol} · ${item.source} · ${item.published_at}`;
  if (isHttpUrl(item.url)) {
    const link = document.createElement("a");
    link.href = item.url;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    link.textContent = item.headline;
    li.append(link, document.createTextNode(` · ${meta}`));
  } else {
    li.textContent = `${item.headline} · ${meta}`;
  }
  listEl.append(li);
}

function renderFeed(listEl, items) {
  listEl.replaceChildren();
  if (items.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No calendar events yet.";
    listEl.append(li);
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

function renderNews(listEl, items) {
  listEl.replaceChildren();
  for (const item of items) {
    const li = document.createElement("li");
    const score =
      item.sentiment_score === null || item.sentiment_score === undefined
        ? ""
        : ` · sentiment ${formatNumber(item.sentiment_score)}`;
    const meta = `${item.symbol} · ${item.source} · ${item.published_at}${score}`;
    if (isHttpUrl(item.url)) {
      const link = document.createElement("a");
      link.href = item.url;
      link.rel = "noopener noreferrer";
      link.target = "_blank";
      link.textContent = item.headline;
      li.append(link, document.createTextNode(` · ${meta}`));
    } else {
      li.textContent = `${item.headline} · ${meta}`;
    }
    listEl.append(li);
  }
}

async function load() {
  const statusEl = document.getElementById("status");
  const fxEl = document.getElementById("fx");
  const listEl = document.getElementById("tickers");
  const newsEl = document.getElementById("news");
  const mentionsEl = document.getElementById("mentions");
  const factsEl = document.getElementById("facts");
  const trendsEl = document.getElementById("trends");
  const demoEl = document.getElementById("demo");
  const calendarEl = document.getElementById("calendar");
  const feedEl = document.getElementById("feed");
  const companiesEl = document.getElementById("companies");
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
      !favoritesResponse.ok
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
    statusEl.textContent = status.worker_last_seen
      ? `Worker last seen ${status.worker_last_seen}`
      : "Worker has not reported yet.";
    fxEl.textContent = `${formatFx("USD/JPY", fx.usd_jpy)}; ${formatFx("USD/UAH", fx.usd_uah)}`;
    listEl.replaceChildren();
    for (const item of prices.items) {
      const li = document.createElement("li");
      if (item.close && item.session_date) {
        li.textContent = `${item.symbol} · ${item.name_en} · ${formatNumber(item.close)} ${item.currency} · session ${item.session_date}`;
      } else {
        li.textContent = `${item.symbol} · ${item.name_en}`;
      }
      listEl.append(li);
    }
    if (prices.items.length === 0) {
      const li = document.createElement("li");
      li.textContent = "No tickers yet.";
      listEl.append(li);
    }
    renderFacts(factsEl, facts.items || []);
    renderTrends(trendsEl, trends.items || []);
    renderDemo(demoEl, demo.items || [], demo.disclaimer);
    renderCalendar(calendarEl, calendar.items || []);
    renderFeed(feedEl, feed.items || []);
    renderCompanies(companiesEl, companies.items || []);
    if (window.MvsFavorites) {
      window.MvsFavorites.mountFavorites({
        studios: favorites.studios || [],
        games: favorites.games || [],
      });
    }
    renderNews(newsEl, news.items || []);
    renderMentions(mentionsEl, mentions.items || []);
  } catch (_error) {
    statusEl.textContent = "Data is unavailable.";
    fxEl.textContent = "";
  }
}

load();

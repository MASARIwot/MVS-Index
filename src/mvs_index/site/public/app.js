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

function renderMentions(listEl, items) {
  listEl.replaceChildren();
  for (const item of items) {
    const li = document.createElement("li");
    li.textContent = `${item.title} · ${mentionLabel(item.source)} · ${formatNumber(item.value)} · ${item.snapshot_date}`;
    listEl.append(li);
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
  try {
    const [statusResponse, pricesResponse, fxResponse, newsResponse, mentionsResponse] =
      await Promise.all([
        fetch("/api/v1/status"),
        fetch("/api/v1/prices"),
        fetch("/api/v1/fx"),
        fetch("/api/v1/news"),
        fetch("/api/v1/mentions"),
      ]);
    if (
      !statusResponse.ok ||
      !pricesResponse.ok ||
      !fxResponse.ok ||
      !newsResponse.ok ||
      !mentionsResponse.ok
    ) {
      throw new Error("unavailable");
    }
    const status = await statusResponse.json();
    const prices = await pricesResponse.json();
    const fx = await fxResponse.json();
    const news = await newsResponse.json();
    const mentions = await mentionsResponse.json();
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
    renderNews(newsEl, news.items || []);
    renderMentions(mentionsEl, mentions.items || []);
  } catch (_error) {
    statusEl.textContent = "Data is unavailable.";
    fxEl.textContent = "";
  }
}

load();

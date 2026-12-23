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

async function load() {
  const statusEl = document.getElementById("status");
  const fxEl = document.getElementById("fx");
  const listEl = document.getElementById("tickers");
  try {
    const [statusResponse, pricesResponse, fxResponse] = await Promise.all([
      fetch("/api/v1/status"),
      fetch("/api/v1/prices"),
      fetch("/api/v1/fx"),
    ]);
    if (!statusResponse.ok || !pricesResponse.ok || !fxResponse.ok) {
      throw new Error("unavailable");
    }
    const status = await statusResponse.json();
    const prices = await pricesResponse.json();
    const fx = await fxResponse.json();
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
  } catch (_error) {
    statusEl.textContent = "Data is unavailable.";
    fxEl.textContent = "";
  }
}

load();

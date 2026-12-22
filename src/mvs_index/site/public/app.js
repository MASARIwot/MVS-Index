async function load() {
  const statusEl = document.getElementById("status");
  const listEl = document.getElementById("tickers");
  try {
    const [statusResponse, tickersResponse] = await Promise.all([
      fetch("/api/v1/status"),
      fetch("/api/v1/tickers"),
    ]);
    if (!statusResponse.ok || !tickersResponse.ok) {
      throw new Error("unavailable");
    }
    const status = await statusResponse.json();
    const tickers = await tickersResponse.json();
    statusEl.textContent = status.worker_last_seen
      ? `Worker last seen ${status.worker_last_seen}`
      : "Worker has not reported yet.";
    listEl.replaceChildren();
    for (const item of tickers.items) {
      const li = document.createElement("li");
      li.textContent = `${item.symbol} · ${item.name_en}`;
      listEl.append(li);
    }
    if (tickers.items.length === 0) {
      const li = document.createElement("li");
      li.textContent = "No tickers yet.";
      listEl.append(li);
    }
  } catch (_error) {
    statusEl.textContent = "Data is unavailable.";
  }
}

load();

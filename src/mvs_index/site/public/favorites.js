const STORAGE_KEY = "mvs-index.favorites";

function uniquePositiveIds(values) {
  const seen = new Set();
  const ordered = [];
  if (!Array.isArray(values)) {
    return ordered;
  }
  for (const value of values) {
    if (!Number.isInteger(value) || value < 1 || seen.has(value)) {
      continue;
    }
    seen.add(value);
    ordered.push(value);
  }
  return ordered;
}

function emptySelection() {
  return { studios: [], games: [] };
}

function readSelection(storage) {
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (!raw) {
      return emptySelection();
    }
    const parsed = JSON.parse(raw);
    return {
      studios: uniquePositiveIds(parsed.studios),
      games: uniquePositiveIds(parsed.games),
    };
  } catch (_error) {
    return emptySelection();
  }
}

function writeSelection(storage, selection) {
  storage.setItem(
    STORAGE_KEY,
    JSON.stringify({
      studios: uniquePositiveIds(selection.studios),
      games: uniquePositiveIds(selection.games),
    }),
  );
}

function catalogIds(items) {
  return (items || []).map((item) => item.id).filter((id) => Number.isInteger(id) && id > 0);
}

function keepKnown(selection, catalog) {
  const studios = new Set(catalogIds(catalog.studios));
  const games = new Set(catalogIds(catalog.games));
  return {
    studios: uniquePositiveIds(selection.studios).filter((id) => studios.has(id)),
    games: uniquePositiveIds(selection.games).filter((id) => games.has(id)),
  };
}

function companiesFor(catalog, selection) {
  const kept = keepKnown(selection, catalog);
  if (kept.studios.length === 0 && kept.games.length === 0) {
    return [];
  }
  const chosenStudios = new Set(kept.studios);
  const chosenGames = new Set(kept.games);
  const bySymbol = new Map();
  for (const item of catalog.studios || []) {
    if (!chosenStudios.has(item.id)) {
      continue;
    }
    for (const company of item.companies || []) {
      if (company && company.symbol && !bySymbol.has(company.symbol)) {
        bySymbol.set(company.symbol, company);
      }
    }
  }
  for (const item of catalog.games || []) {
    if (!chosenGames.has(item.id)) {
      continue;
    }
    for (const company of item.companies || []) {
      if (company && company.symbol && !bySymbol.has(company.symbol)) {
        bySymbol.set(company.symbol, company);
      }
    }
  }
  return Array.from(bySymbol.values()).sort((left, right) =>
    String(left.symbol).localeCompare(String(right.symbol)),
  );
}

function toggleId(ids, itemId, marked) {
  const next = uniquePositiveIds(ids);
  if (marked) {
    if (!next.includes(itemId)) {
      next.push(itemId);
    }
    return next;
  }
  return next.filter((id) => id !== itemId);
}

function renderFavoriteChoices(listEl, items, selectedIds, kind, onToggle) {
  listEl.replaceChildren();
  if (!items || items.length === 0) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = kind === "studio" ? "No studios yet." : "No games yet.";
    listEl.append(li);
    return;
  }
  const selected = new Set(selectedIds);
  for (const item of items) {
    const li = document.createElement("li");
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = selected.has(item.id);
    box.addEventListener("change", () => onToggle(kind, item.id, box.checked));
    label.append(box, document.createTextNode(` ${item.name_en}`));
    li.append(label);
    listEl.append(li);
  }
}

function renderFavoriteCompanies(listEl, companies, selection) {
  listEl.replaceChildren();
  if (!selection.studios.length && !selection.games.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "No favorites yet.";
    listEl.append(li);
    return;
  }
  if (companies.length === 0) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "No linked companies yet.";
    listEl.append(li);
    return;
  }
  for (const company of companies) {
    const li = document.createElement("li");
    li.textContent = `${company.symbol} · ${company.name_en}`;
    listEl.append(li);
  }
}

function mountFavorites(catalog) {
  const studiosEl = document.getElementById("favorite-studios");
  const gamesEl = document.getElementById("favorite-games");
  const companiesEl = document.getElementById("favorite-companies");
  if (!studiosEl || !gamesEl || !companiesEl) {
    return;
  }
  const storage = window.localStorage;
  let selection = keepKnown(readSelection(storage), catalog);
  writeSelection(storage, selection);

  function redraw() {
    renderFavoriteChoices(studiosEl, catalog.studios || [], selection.studios, "studio", onToggle);
    renderFavoriteChoices(gamesEl, catalog.games || [], selection.games, "game", onToggle);
    renderFavoriteCompanies(companiesEl, companiesFor(catalog, selection), selection);
  }

  function onToggle(kind, itemId, marked) {
    if (kind === "studio") {
      selection = { studios: toggleId(selection.studios, itemId, marked), games: selection.games };
    } else {
      selection = { studios: selection.studios, games: toggleId(selection.games, itemId, marked) };
    }
    selection = keepKnown(selection, catalog);
    writeSelection(storage, selection);
    redraw();
  }

  redraw();
}

window.MvsFavorites = {
  STORAGE_KEY,
  emptySelection,
  readSelection,
  writeSelection,
  keepKnown,
  companiesFor,
  mountFavorites,
};

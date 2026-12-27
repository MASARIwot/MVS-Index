/* Read-only overview of supplemental sources and unresolved identifier mappings. */
(function () {
  const panel = document.getElementById("sources-panel");
  const status = document.getElementById("sources-status");
  const unresolved = document.getElementById("sources-unresolved");
  let generation = 0;

  function node(tag, text) {
    const item = document.createElement(tag);
    item.textContent = text;
    return item;
  }

  async function setSignedIn(signedIn) {
    const current = ++generation;
    panel.hidden = !signedIn;
    status.replaceChildren();
    unresolved.replaceChildren();
    if (!signedIn) {
      return;
    }
    try {
      const response = await fetch("/api/v1/admin/sources", { credentials: "same-origin" });
      if (!response.ok) {
        throw new Error("unavailable");
      }
      const data = await response.json();
      if (current !== generation) {
        return;
      }
      for (const provider of data.providers) {
        let state = "очікує першого збору";
        if (!provider.enabled) {
          state = "вимкнено: ключ API не налаштовано";
        } else if (provider.failures > 0) {
          state = "помилка збору; збережені дані залишаються доступними до завершення строку зберігання";
        } else if (provider.last_success_at) {
          state = "останній успішний збір: " + new Date(provider.last_success_at).toLocaleString("uk-UA", { timeZone: "Europe/Oslo" }) + " (Осло)";
        }
        const suffix = provider.provider === "animeschedule_episodes" ? " — розклад епізодів" : "";
        status.append(node("li", `${provider.name}${suffix}: ${state}`));
      }
      const names = {
        ann: "Anime News Network",
        wikidata: "Wikidata",
        tmdb: "TMDB",
        tmdb_tv: "TMDB (телесеріал)",
        tmdb_movie: "TMDB (фільм)",
        shoboi: "Shoboi Calendar",
        tvmaze: "TVmaze",
      };
      for (const title of data.unresolved) {
        const entries = title.identifiers.map((item) => {
          const name = names[item.provider] || item.provider;
          if (item.status === "ambiguous") {
            const candidates = item.candidates.length ? ` (${item.candidates.join(", ")})` : "";
            return `${name}: неоднозначно${candidates}`;
          }
          return `${name}: немає відповідності`;
        });
        unresolved.append(node("li", `${title.name} — ${entries.join("; ")}`));
      }
      if (!data.unresolved.length) {
        unresolved.append(node("li", "Невизначених відповідностей немає."));
      }
    } catch (_error) {
      if (current === generation) {
        status.replaceChildren(node("li", "Не вдалося завантажити стан джерел даних."));
      }
    }
  }

  window.MvsAdminSources = { setSignedIn };
})();

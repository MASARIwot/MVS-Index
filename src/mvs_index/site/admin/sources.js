/* Read-only overview of supplemental sources and unresolved identifier mappings. */
(function () {
  const panel = document.getElementById("sources-panel");
  const status = document.getElementById("sources-status");
  const unresolved = document.getElementById("sources-unresolved");
  const runs = document.getElementById("sources-runs");
  let generation = 0;

  const runKinds = { collect: "збір", backfill: "перенесення історії", reconcile: "звірка", mapping: "зіставлення", aggregate: "агрегація" };
  const runStates = { running: "триває", ok: "успішно", partial: "частково", failed: "помилка" };
  const runReasons = {
    not_in_source: "немає в джерелі",
    no_stats: "без статистики",
    next_day: "перенесено на наступну добу",
    error: "збій",
    pending: "очікує",
    mismatch: "розбіжності",
    no_mapping: "без зіставлення",
    ambiguous: "потребує перевірки",
    not_loaded: "ще не завантажено",
    gone: "статтю видалено",
    suspect: "різке падіння",
  };

  function runText(run) {
    const unit =
      run.kind === "collect" && run.source === "wikipedia"
        ? "статей"
        : run.kind === "collect" || run.kind === "mapping"
          ? "тайтлів"
          : "значень";
    const parts = [
      `${run.target_day} (UTC) · ${run.name} · ${runKinds[run.kind] || run.kind}: ${runStates[run.status] || run.status}`,
      `отримано ${run.received} з ${run.expected} ${unit}`,
    ];
    for (const [reason, count] of Object.entries(run.missing || {})) {
      parts.push(`${runReasons[reason] || reason}: ${count}`);
    }
    if (run.error) {
      parts.push(run.error);
    }
    return parts.join(" · ");
  }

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
    runs.replaceChildren();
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
      for (const run of data.runs || []) {
        runs.append(node("li", runText(run)));
      }
      if (!runs.children.length) {
        runs.append(node("li", "Записів у журналі ще немає."));
      }
      const names = {
        ann: "Anime News Network",
        wikidata: "Wikidata",
        tmdb: "TMDB",
        tmdb_tv: "TMDB (телесеріал)",
        tmdb_movie: "TMDB (фільм)",
        shoboi: "Shoboi Calendar",
        tvmaze: "TVmaze",
        madb: "Media Arts Database",
        jawikipedia: "Японська Вікіпедія",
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
        const row = node("li", `${title.name} — ${entries.join("; ")}`);
        for (const item of title.identifiers) {
          for (const record of item.records || []) {
            try {
              const url = new URL(record.url);
              if (url.protocol !== "https:") {
                continue;
              }
              const link = node("a", `${names[item.provider] || item.provider}: ${record.title}`);
              link.href = url.href;
              link.target = "_blank";
              link.rel = "noopener noreferrer";
              row.append(document.createTextNode(" · "), link);
            } catch (_error) {
              // The candidate identifier remains visible without a link.
            }
          }
        }
        unresolved.append(row);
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

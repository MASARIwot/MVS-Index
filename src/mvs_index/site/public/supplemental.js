/* Stored supplemental anime data and attribution for the sources displayed. */
(function (root) {
  const PROVIDERS = new Map([
    ["anilist", "AniList"],
    ["ann", "Anime News Network"],
    ["wikidata", "Wikidata"],
    ["mal", "MyAnimeList"],
    ["anidb", "AniDB"],
    ["kitsu", "Kitsu"],
    ["tvdb", "TVDB"],
    ["imdb", "IMDb"],
    ["tmdb_tv", "TMDB (телесеріал)"],
    ["tmdb_movie", "TMDB (фільм)"],
    ["shoboi", "Shoboi Calendar"],
    ["tvmaze", "TVmaze"],
    ["animeschedule", "AnimeSchedule.net"],
  ]);
  const MAPPINGS = new Map([
    ["fribb", "Fribb anime-lists"],
    ["wikidata", "Wikidata"],
    ["anilist", "AniList"],
    ["animeschedule", "AnimeSchedule.net"],
  ]);
  const FIELDS = new Map([
    ["title", "Назва"],
    ["title_uk", "Українська назва"],
    ["title_native", "Оригінальна назва"],
    ["alternative_titles", "Інші назви"],
    ["genres", "Жанри"],
    ["start_date", "Початок"],
    ["end_date", "Завершення"],
    ["format", "Формат"],
    ["status", "Статус"],
    ["episodes", "Кількість епізодів"],
    ["studios", "Студії"],
    ["companies", "Компанії та їхні ролі"],
    ["score", "Оцінка"],
    ["description", "Опис"],
  ]);
  const PROVENANCE = new Map([
    ["name_en", "Англійська назва"],
    ["name_uk", "Назва українською"],
    ["poster", "Постер"],
    ["description", "Опис"],
    ["average_score", "Середня оцінка"],
    ["alternative_score", "Оцінка"],
    ["genres", "Жанри"],
    ["studios", "Студії"],
    ["other_studios", "Інші виробничі компанії"],
    ["format", "Формат"],
    ["season", "Сезон"],
    ["season_year", "Рік сезону"],
    ["status", "Статус"],
    ["episodes", "Кількість епізодів"],
    ["start_date", "Початок"],
    ["end_date", "Завершення"],
    ["relations", "Пов’язані тайтли"],
  ]);
  const FORMATS = new Map([
    ["TV", "Телесеріал"],
    ["TV_SHORT", "Короткий телесеріал"],
    ["MOVIE", "Фільм"],
    ["SPECIAL", "Спецвипуск"],
    ["OVA", "OVA"],
    ["ONA", "ONA"],
    ["MUSIC", "Музичне відео"],
  ]);
  const STATUSES = new Map([
    ["FINISHED", "Завершено"],
    ["RELEASING", "Виходить"],
    ["NOT_YET_RELEASED", "Ще не вийшло"],
    ["CANCELLED", "Скасовано"],
    ["HIATUS", "На перерві"],
  ]);

  function list(value) {
    return Array.isArray(value) ? value : [];
  }

  function element(tag, className = "", content) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (content !== undefined && content !== null) {
      node.textContent = String(content);
    }
    return node;
  }

  function externalLink(url, label) {
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "https:") {
        const anchor = element("a", "", label);
        anchor.href = parsed.href;
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        return anchor;
      }
    } catch (_error) {
      // Render the label when no valid source link is available.
    }
    return element("span", "", label);
  }

  function credit(info, prefix = "Джерело: ") {
    const node = element("span", "source-credit");
    if (info && info.source === "mikai") {
      node.append(mikaiCredit(null));
    } else if (info) {
      node.append(document.createTextNode(prefix));
      node.append(externalLink(info.url || info.source_url, info.name || info.source_name || info.source));
    }
    return node;
  }

  function formatDate(value) {
    const raw = String(value || "");
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
      return raw.split("-").reverse().join(".");
    }
    if (/^\d{4}-\d{2}$/.test(raw)) {
      return raw.split("-").reverse().join(".");
    }
    return raw;
  }

  function collected(value) {
    const date = new Date(value);
    if (!value || Number.isNaN(date.getTime())) {
      return "";
    }
    return new Intl.DateTimeFormat("uk-UA", {
      timeZone: "Europe/Oslo",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }).format(date);
  }

  function fact(container, label, value, wide = label === "Опис") {
    const row = element(
      "div",
      wide ? "title-details-fact supplemental-wide" : "title-details-fact",
    );
    const dd = element("dd");
    if (value instanceof Node) {
      dd.append(value);
    } else {
      dd.textContent = String(value);
    }
    row.append(element("dt", "", label), dd);
    container.append(row);
  }

  function fieldValue(field, value) {
    if (field === "start_date" || field === "end_date") {
      return formatDate(value);
    }
    if (field === "format") {
      return FORMATS.get(value) || value;
    }
    if (field === "status") {
      return STATUSES.get(value) || value;
    }
    if (field === "score" && value && typeof value === "object") {
      const votes = Number.isInteger(value.votes)
        ? ` (голосів: ${value.votes.toLocaleString("uk-UA")})`
        : "";
      return `${Number(value.value).toLocaleString("uk-UA")} / ${value.scale}${votes}`;
    }
    if (Array.isArray(value)) {
      if (field === "companies" || field === "studios") {
        const items = element("ul", "title-details-list");
        for (const item of value) {
          if (!item || !item.name) {
            continue;
          }
          const role =
            item.role && root.MvsTitleDetails && root.MvsTitleDetails.roleLabel
              ? root.MvsTitleDetails.roleLabel(item.role)
              : item.role;
          items.append(
            element("li", "", role ? `${item.name} — ${role}` : item.name),
          );
        }
        return items;
      }
      if (field === "genres" && root.MvsTitleDetails && root.MvsTitleDetails.genreLabel) {
        return value.map((genre) => root.MvsTitleDetails.genreLabel(genre)).join(", ");
      }
      return value.join(", ");
    }
    return value;
  }

  const MIKAI_CREDIT = "Дані: mikai.me";
  const MIKAI_KINDS = new Map([
    ["voice", "Озвучення"],
    ["sub", "Субтитри"],
  ]);
  const MIKAI_LISTS = new Map([
    ["watching", "Дивляться"],
    ["completed", "Переглянули"],
    ["planned", "Заплановано"],
    ["paused", "Відклали"],
    ["dropped", "Покинули"],
  ]);
  const MIKAI_TEAM_PREVIEW = 3;
  const MIKAI_HISTORY_LIMIT = 30;

  function mikaiCredit(data) {
    const info = (data && data.attribution) || {};
    return externalLink(info.url || "https://mikai.me", info.text || MIKAI_CREDIT);
  }

  function mikaiData(payload) {
    const data = payload && payload.supplemental && payload.supplemental.mikai;
    return data && typeof data === "object" ? data : null;
  }

  function formatNumber(value) {
    return Number(value).toLocaleString("uk-UA");
  }

  function isNumber(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  function mikaiReleases(data) {
    return list(data.releases).filter(
      (release) =>
        release &&
        MIKAI_KINDS.has(release.kind) &&
        list(release.teams).some((team) => team && team.name),
    );
  }

  function releaseItem(release) {
    const item = element("li");
    list(release.teams)
      .filter((team) => team && team.name)
      .forEach((team, index) => {
        if (index) {
          item.append(document.createTextNode(" і "));
        }
        item.append(externalLink(team.url, team.name));
      });
    const notes = [];
    if (release.collaboration) {
      notes.push("спільний реліз");
    }
    if (isNumber(release.episodes) && release.episodes > 0) {
      notes.push(`епізодів: ${formatNumber(release.episodes)}`);
    }
    const updated = collected(release.updated_at);
    if (updated) {
      notes.push(`оновлено ${updated}`);
    }
    if (notes.length) {
      item.append(element("span", "muted", ` · ${notes.join(" · ")}`));
    }
    return item;
  }

  function mikaiTeams(data) {
    const releases = mikaiReleases(data);
    if (!releases.length) {
      return null;
    }
    const names = [
      ...new Set(releases.flatMap((release) => list(release.teams).map((team) => team && team.name))),
    ].filter(Boolean);
    const preview = names.slice(0, MIKAI_TEAM_PREVIEW).join(", ");
    const rest = names.length - MIKAI_TEAM_PREVIEW;
    const disclosure = element("details", "title-details-disclosure mikai-teams");
    disclosure.append(
      element(
        "summary",
        "",
        `Український переклад: ${preview}${rest > 0 ? ` та ще ${rest}` : ""}`,
      ),
    );
    const groups = element("dl", "title-details-facts mikai-team-groups");
    for (const [kind, label] of MIKAI_KINDS) {
      const matching = releases.filter((release) => release.kind === kind);
      if (!matching.length) {
        continue;
      }
      const items = element("ul", "title-details-list");
      items.append(...matching.map(releaseItem));
      fact(groups, label, items);
    }
    disclosure.append(groups);
    return disclosure;
  }

  function mikaiOverview(payload) {
    const data = mikaiData(payload);
    if (!data) {
      return null;
    }
    const provenance = payload.supplemental.provenance || {};
    const teams = mikaiTeams(data);
    const used = ["name_uk", "description"].some(
      (field) => provenance[field] && provenance[field].source === "mikai",
    );
    return teams || used ? { teams, credit: mikaiCredit(data) } : null;
  }

  function mikaiScore(label, value, votes) {
    if (!isNumber(value)) {
      return "";
    }
    const count = isNumber(votes) ? ` (голосів: ${formatNumber(votes)})` : "";
    return `${label} ${formatNumber(value)} / 10${count}`;
  }

  function mikaiCounts(point) {
    return [
      isNumber(point.views) ? `Перегляди: ${formatNumber(point.views)}` : "",
      isNumber(point.list_users) ? `У списках: ${formatNumber(point.list_users)}` : "",
    ].filter(Boolean);
  }

  function mikaiSeries(data) {
    const points = list(data && data.stats).filter(Boolean);
    if (!points.length) {
      return null;
    }
    const latest = points[points.length - 1];
    const summary = [
      ...mikaiCounts(latest),
      mikaiScore("Mikai", latest.mikai_score, latest.mikai_votes),
      mikaiScore("Hikka", latest.hikka_score, latest.hikka_votes),
      formatDate(latest.snapshot_date),
    ].filter(Boolean);
    const block = element("div", "supplemental-series mikai-series");
    const attribution = element("span", "source-credit");
    attribution.append(mikaiCredit(data));
    block.append(element("p", "", summary.join(" · ")), attribution);

    const lists = latest.lists || {};
    const breakdown = [...MIKAI_LISTS]
      .filter(([status]) => isNumber(lists[status]))
      .map(([status, label]) => `${label}: ${formatNumber(lists[status])}`);
    if (breakdown.length || points.length > 1) {
      const more = element("details", "supplemental-details");
      more.append(element("summary", "", points.length > 1 ? "Списки та історія Mikai" : "Списки Mikai"));
      if (breakdown.length) {
        more.append(element("p", "", breakdown.join(" · ")));
      }
      if (points.length > 1) {
        const items = element("ul", "stack");
        for (const point of points.slice(-MIKAI_HISTORY_LIMIT).reverse()) {
          const values = [
            ...mikaiCounts(point),
            mikaiScore("Mikai", point.mikai_score, point.mikai_votes),
          ].filter(Boolean);
          items.append(element("li", "", [formatDate(point.snapshot_date), ...values].join(" · ")));
        }
        more.append(items);
      }
      block.append(more);
    }
    return block;
  }

  function mikaiSection(data) {
    const section = element("section", "card supplemental-source supplemental-mikai");
    section.dataset.source = "mikai";
    const content = element("details", "supplemental-details");
    const facts = element("dl", "title-details-facts");
    fact(facts, "ID Mikai", externalLink(data.url, data.external_id));
    if (data.title_uk) {
      fact(facts, "Українська назва", data.title_uk);
    }
    if (data.description) {
      fact(facts, "Опис", data.description);
    }
    const replaced = data.replaced_description;
    if (replaced && replaced.text) {
      const original = element("span", "", replaced.text);
      original.lang = "en";
      fact(facts, `Опис англійською (${replaced.name || "інше джерело"})`, original, true);
    }
    content.append(element("summary", "", "Показати збережені відомості"), facts);
    const attribution = element("p", "supplemental-attribution");
    attribution.append(mikaiCredit(data));
    const when = collected(data.collected_at);
    if (when) {
      attribution.append(document.createTextNode(` · Збережено ${when}`));
    }
    section.append(element("h2", "", "Дані Mikai"), content, attribution);
    return section;
  }

  function renderTitle(payload) {
    const data = payload && payload.supplemental;
    if (!data || typeof data !== "object") {
      return [];
    }
    const sections = [];
    const mikai = mikaiData(payload);
    if (mikai) {
      sections.push(mikaiSection(mikai));
    }

    for (const source of list(data.sources)) {
      const fields = source.fields || {};
      const section = element("section", "card supplemental-source");
      section.dataset.source = source.source;
      const heading = element("h2", "", `Дані ${source.name}`);
      const content = element("details", "supplemental-details");
      // Anime News Network company roles are useful even when AniList has the main fields.
      const summary = element("summary", "", "Показати збережені відомості");
      const facts = element("dl", "title-details-facts");
      for (const [field, label] of FIELDS) {
        const value = fields[field];
        if (value === undefined || value === null || value === "") {
          continue;
        }
        fact(facts, label, fieldValue(field, value));
      }
      content.append(summary, facts);
      const attribution = element("p", "supplemental-attribution");
      attribution.append(
        externalLink(source.url, `Докладніше на ${source.name}`),
      );
      const when = collected(source.collected_at);
      if (when) {
        attribution.append(document.createTextNode(` · Збережено ${when}`));
      }
      if (source.source === "tvmaze") {
        attribution.append(document.createTextNode(" · "));
        attribution.append(
          externalLink("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA"),
        );
      }
      section.append(heading, content, attribution);
      if (source.source === "ann") {
        content.open = true;
      }
      sections.push(section);
    }

    for (const source of list(data.japanese)) {
      if (!source || source.status !== "matched") {
        continue;
      }
      const section = element("section", "card supplemental-source supplemental-japanese");
      section.dataset.source = source.source;
      const heading =
        source.source === "jawikipedia"
          ? "Японська Вікіпедія"
          : "Media Arts Database";
      section.append(element("h2", "", heading));
      const facts = element("dl", "title-details-facts");

      for (const [field, label] of [
        ["titles", "Японські назви"],
        ["creators", "Автори та творці"],
        ["publishers", "Видавці"],
      ]) {
        const values = list(source[field]).filter(
          (value) => typeof value === "string" && value.trim(),
        );
        if (!values.length) {
          continue;
        }
        const items = element("ul", "title-details-list");
        items.lang = "ja";
        for (const value of values) {
          items.append(element("li", "", value));
        }
        fact(facts, label, items);
      }
      if (typeof source.description === "string" && source.description.trim()) {
        const description = element("span", "", source.description);
        description.lang = "ja";
        fact(facts, "Опис", description);
      }
      section.append(facts);

      const attribution = element("p", "supplemental-attribution");
      attribution.append(document.createTextNode("Джерело: "));
      const sourceName =
        source.source === "madb"
          ? "Media Arts Database, National Center for Art Research"
          : "Автори японської Вікіпедії";
      attribution.append(externalLink(source.url, sourceName));
      if (source.license_url && source.license) {
        attribution.append(
          document.createTextNode(" · "),
          externalLink(
            source.license_url,
            source.source === "madb" ? "Умови використання" : source.license,
          ),
        );
      }
      const revision = source.original && source.original.revision_url;
      if (revision) {
        attribution.append(
          document.createTextNode(" · "),
          externalLink(revision, "Збережена версія статті"),
        );
      }
      attribution.append(
        document.createTextNode(" · Дані відібрано та впорядковано MVS-Index."),
      );
      section.append(attribution);
      sections.push(section);
    }

    const episodes = list(data.episodes);
    if (episodes.length) {
      const section = element("section", "card supplemental-episodes");
      section.append(element("h2", "", "Найближчі епізоди з інших джерел"));
      const items = element("ul", "stack");
      const formatter = new Intl.DateTimeFormat("uk-UA", {
        timeZone: "Europe/Oslo",
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      });
      for (const episode of episodes) {
        const date = new Date(episode.airing_at);
        if (Number.isNaN(date.getTime())) {
          continue;
        }
        const item = element("li");
        const channel = episode.channel ? ` · ${episode.channel}` : "";
        item.append(
          element(
            "span",
            "",
            `Епізод ${episode.episode} · ${formatter.format(date)} (Осло)${channel}`,
          ),
          credit(episode),
        );
        items.append(item);
      }
      section.append(items);
      sections.push(section);
    }

    const popularity = list(data.popularity);
    const mikaiStats = mikaiSeries(mikai);
    if (popularity.length || mikaiStats) {
      const section = element("section", "card supplemental-popularity");
      section.append(element("h2", "", "Популярність в інших джерелах"));
      for (const series of popularity) {
        const points = list(series.points);
        if (!points.length) {
          continue;
        }
        const latest = points[points.length - 1];
        const block = element("div", "supplemental-series");
        block.append(
          element(
            "p",
            "",
            `${Number(latest.value).toLocaleString("uk-UA")} · ${formatDate(latest.snapshot_date)}`,
          ),
          credit(series),
        );
        if (points.length > 1) {
          const history = element("details", "supplemental-details");
          history.append(element("summary", "", "Історія"));
          const items = element("ul", "stack");
          for (const point of points.slice().reverse()) {
            items.append(
              element(
                "li",
                "",
                `${formatDate(point.snapshot_date)} · ${Number(point.value).toLocaleString("uk-UA")}`,
              ),
            );
          }
          history.append(items);
          block.append(history);
        }
        section.append(block);
      }
      if (mikaiStats) {
        section.append(mikaiStats);
      }
      sections.push(section);
    }

    const identifiers = list(data.identifiers);
    if (identifiers.length) {
      const section = element("section", "card supplemental-identifiers");
      section.append(element("h2", "", "Ідентифікатори та джерела даних"));
      const details = element("details", "supplemental-details");
      details.append(element("summary", "", "Показати ідентифікатори"));
      const facts = element("dl", "title-details-facts");
      for (const identifier of identifiers) {
        const label = PROVIDERS.get(identifier.provider) || identifier.provider;
        const value = element("div");
        if (identifier.status === "resolved" && identifier.id) {
          value.append(externalLink(identifier.url, identifier.id));
          if (Number.isInteger(identifier.season)) {
            value.append(document.createTextNode(` · сезон ${identifier.season}`));
          }
          const mappings = list(identifier.mapping_sources)
            .map((source) => MAPPINGS.get(source) || source)
            .filter((source) => source !== label);
          if (mappings.length) {
            value.append(
              element("span", "source-credit", `Відповідність: ${mappings.join(", ")}`),
            );
          }
        } else if (identifier.status === "ambiguous") {
          value.textContent = "Неоднозначна відповідність";
        } else {
          value.textContent = "Відповідність не знайдено";
        }
        fact(facts, label, value);
      }
      details.append(facts);
      const license = element("p", "supplemental-attribution");
      license.append(
        document.createTextNode("Відповідності ідентифікаторів: "),
        externalLink("https://github.com/Fribb/anime-lists", "Fribb anime-lists"),
        document.createTextNode(" ("),
        externalLink("https://opendatacommons.org/licenses/odbl/1-0/", "ODbL 1.0"),
        document.createTextNode("), "),
        externalLink("https://www.wikidata.org/", "Wikidata"),
        document.createTextNode(" (CC0)."),
      );
      details.append(license);
      section.append(details);

      const provenance = data.provenance || {};
      const entries = Object.entries(provenance).filter(([field]) => PROVENANCE.has(field));
      if (entries.length) {
        const origin = element("details", "supplemental-details");
        origin.append(element("summary", "", "Джерело кожного показаного поля"));
        const originFacts = element("dl", "title-details-facts");
        for (const [field, info] of entries) {
          fact(originFacts, PROVENANCE.get(field), externalLink(info.url, info.name || info.source));
        }
        origin.append(originFacts);
        section.append(origin);
      }
      sections.push(section);
    }
    return sections;
  }

  function collapseSource(section) {
    const heading = section.querySelector(":scope > h2");
    const title = heading ? heading.textContent : "";
    if (heading) {
      heading.remove();
    }
    section.classList.remove("card");
    section.classList.add("title-source-row");

    const existing = section.querySelector(":scope > details.supplemental-details");
    if (existing && !section.classList.contains("supplemental-identifiers")) {
      existing.open = false;
      existing.querySelector(":scope > summary").textContent = title;
      return section;
    }

    const disclosure = element("details", "supplemental-details");
    disclosure.append(element("summary", "", title));
    const attribution = section.classList.contains("supplemental-japanese")
      ? section.querySelector(":scope > .supplemental-attribution")
      : null;
    for (const child of [...section.children]) {
      if (child !== attribution) {
        disclosure.append(child);
      }
    }
    section.append(disclosure);
    if (attribution) {
      section.append(attribution);
    }
    return section;
  }

  function renderTitleGroups(payload) {
    const groups = { popularity: null, episodes: null, sources: null };
    const rows = [];
    for (const section of renderTitle(payload)) {
      if (section.classList.contains("supplemental-popularity")) {
        groups.popularity = section;
        section.classList.remove("card");
        section.classList.add("title-chart-supplement");
        const heading = section.querySelector(":scope > h2");
        if (heading) {
          heading.replaceWith(element("h3", "", heading.textContent));
        }
      } else if (section.classList.contains("supplemental-episodes")) {
        groups.episodes = section;
        section.classList.remove("card");
        section.classList.add("title-feed-supplement");
        const heading = section.querySelector(":scope > h2");
        if (heading) {
          heading.replaceWith(element("h3", "", heading.textContent));
        }
      } else {
        rows.push(collapseSource(section));
      }
    }

    const data = payload && payload.supplemental;
    if (data && !list(data.identifiers).length) {
      const entries = Object.entries(data.provenance || {}).filter(([field, info]) =>
        PROVENANCE.has(field) && info,
      );
      if (entries.length) {
        const section = element("section", "supplemental-identifiers title-source-row");
        const disclosure = element("details", "supplemental-details");
        disclosure.append(element("summary", "", "Джерело кожного показаного поля"));
        const facts = element("dl", "title-details-facts");
        for (const [field, info] of entries) {
          fact(facts, PROVENANCE.get(field), externalLink(info.url, info.name || info.source));
        }
        disclosure.append(facts);
        section.append(disclosure);
        rows.push(section);
      }
    }

    if (rows.length) {
      const container = element("section", "card title-page-sources");
      const disclosure = element("details", "title-sources-disclosure");
      disclosure.append(
        element("summary", "", "Додаткова інформація та джерела"),
        ...rows,
      );
      container.append(disclosure);
      groups.sources = container;
    }
    return groups;
  }

  function japaneseOverview(payload) {
    const data = (payload && payload.supplemental) || {};
    const japanese = list(data.japanese).filter(
      (source) => source && source.status === "matched",
    );
    const strings = (values) =>
      list(values).filter((value) => typeof value === "string" && value.trim());
    const nativeNames = list(data.sources)
      .map((source) => source && source.fields && source.fields.title_native)
      .filter((value) => typeof value === "string" && value.trim());
    const candidates = [
      ...nativeNames,
      ...japanese.flatMap((source) => strings(source.titles)),
    ];
    const originalName =
      candidates.find((value) => /[\u3040-\u30ff\u3400-\u9fff]/.test(value)) ||
      candidates[0] ||
      "";

    // Prefer the original-work creator, keeping the complete credit lists in the source card.
    let selected = null;
    let creators = [];
    for (const source of japanese) {
      const original = strings(source.creators).filter((value) =>
        /^\[(原作|原作者|作者)\]/.test(value),
      );
      if (original.length) {
        selected = source;
        creators = original;
        break;
      }
    }
    if (!selected) {
      selected = japanese.find((source) => strings(source.creators).length) || null;
      creators = selected ? strings(selected.creators).slice(0, 3) : [];
    }

    const lines = [];
    const sources = [];
    function addSource(source) {
      if (!sources.some((item) => item.url === source.url)) {
        sources.push({
          source: source.source,
          name: source.source === "jawikipedia" ? "Японська Вікіпедія" : "Media Arts Database",
          url: source.url,
          license: source.license,
          licenseUrl: source.license_url,
        });
      }
    }
    if (selected) {
      lines.push({ label: "Автори та творці", values: creators, lang: "ja" });
      addSource(selected);
    }
    const publisherSource = japanese.find((source) => strings(source.publishers).length);
    if (publisherSource) {
      lines.push({
        label: "Видавці",
        values: strings(publisherSource.publishers),
        lang: "ja",
      });
      addSource(publisherSource);
    }
    return { originalName, lines, sources };
  }

  const FALLBACK_POSTER =
    /^\/posters\/(tmdb|tvmaze)-([1-9][0-9]*)-(tv|movie|show)-([1-9][0-9]*)-([1-9][0-9]*)\.(jpg|jpeg|png|webp)$/;

  function posterCredits(view) {
    const found = new Map();
    for (const image of view.querySelectorAll("img[src]")) {
      const match = FALLBACK_POSTER.exec(image.getAttribute("src") || "");
      if (!match) {
        continue;
      }
      const [, source, titleId, kind, id] = match;
      const url =
        source === "tmdb"
          ? `https://www.themoviedb.org/${kind}/${id}`
          : `https://www.tvmaze.com/shows/${id}`;
      if (!found.has(url)) {
        found.set(url, {
          source,
          url,
          label:
            image.alt ||
            image.dataset.posterName ||
            [...view.querySelectorAll(`a[href="/titles/${titleId}"]`)]
              .map((anchor) => anchor.textContent.trim())
              .find(Boolean) ||
            (source === "tmdb" ? `TMDB ${id}` : `TVmaze ${id}`),
        });
      }
    }
    return [...found.values()];
  }

  function updatePosterCredits(view) {
    const credits = posterCredits(view);
    const existing = view.querySelector(":scope > .poster-source-credits");
    const signature = JSON.stringify(credits);
    if (existing && existing.dataset.signature === signature) {
      return;
    }
    if (existing) {
      existing.remove();
    }
    if (!credits.length) {
      return;
    }
    const section = element("aside", "card poster-source-credits");
    section.dataset.signature = signature;
    section.setAttribute("aria-label", "Джерела постерів");
    for (const source of ["tmdb", "tvmaze"]) {
      const group = credits.filter((item) => item.source === source);
      if (!group.length) {
        continue;
      }
      const block = element("div", "poster-source-group");
      if (source === "tmdb") {
        const logoLink = externalLink("https://www.themoviedb.org/", "");
        const logo = element("img", "tmdb-logo");
        logo.src = "/img/tmdb-logo.svg";
        logo.alt = "TMDB";
        logo.width = 90;
        logo.height = 12;
        logoLink.replaceChildren(logo);
        block.append(logoLink);
      }
      const paragraph = element("p");
      paragraph.append(
        document.createTextNode(
          source === "tmdb" ? "Постери: TMDB — " : "Постери: TVmaze — ",
        ),
      );
      group.forEach((item, index) => {
        if (index) {
          paragraph.append(document.createTextNode(", "));
        }
        paragraph.append(externalLink(item.url, item.label));
      });
      block.append(paragraph);
      if (source === "tmdb") {
        block.append(
          element(
            "p",
            "",
            "This website uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.",
          ),
        );
      } else {
        const license = element("p");
        license.append(
          externalLink("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA"),
        );
        block.append(license);
      }
      section.append(block);
    }
    view.append(section);
  }

  function observePosters() {
    const view = document.getElementById("view");
    if (!view || typeof MutationObserver === "undefined") {
      return;
    }
    let scheduled = false;
    const observer = new MutationObserver(() => {
      if (scheduled) {
        return;
      }
      scheduled = true;
      requestAnimationFrame(() => {
        scheduled = false;
        updatePosterCredits(view);
      });
    });
    observer.observe(view, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["src"],
    });
    updatePosterCredits(view);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", observePosters);
  } else {
    observePosters();
  }

  root.MvsSupplemental = {
    renderTitle,
    renderTitleGroups,
    japaneseOverview,
    mikaiOverview,
    credit,
    externalLink,
  };
})(typeof globalThis !== "undefined" ? globalThis : this);

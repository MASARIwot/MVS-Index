/* Render descriptive metadata stored by the worker. Missing fields are omitted. */
(function (root) {
  const FORMATS = new Map([
    ["TV", "Телесеріал"],
    ["TV_SHORT", "Короткий телесеріал"],
    ["MOVIE", "Фільм"],
    ["SPECIAL", "Спецвипуск"],
    ["OVA", "OVA"],
    ["ONA", "ONA"],
    ["MUSIC", "Музичне відео"],
  ]);
  const SEASONS = new Map([
    ["WINTER", "Зима"],
    ["SPRING", "Весна"],
    ["SUMMER", "Літо"],
    ["FALL", "Осінь"],
  ]);
  const STATUSES = new Map([
    ["FINISHED", "Завершено"],
    ["RELEASING", "Виходить"],
    ["NOT_YET_RELEASED", "Ще не вийшло"],
    ["CANCELLED", "Скасовано"],
    ["HIATUS", "На перерві"],
  ]);
  const GENRES = new Map([
    ["Action", "Екшн"],
    ["Adventure", "Пригоди"],
    ["Comedy", "Комедія"],
    ["Drama", "Драма"],
    ["Ecchi", "Етті"],
    ["Fantasy", "Фентезі"],
    ["Horror", "Жахи"],
    ["Mahou Shoujo", "Дівчата-чарівниці"],
    ["Mecha", "Меха"],
    ["Music", "Музика"],
    ["Mystery", "Детектив"],
    ["Psychological", "Психологічне"],
    ["Romance", "Романтика"],
    ["Sci-Fi", "Наукова фантастика"],
    ["Slice of Life", "Повсякденність"],
    ["Sports", "Спорт"],
    ["Supernatural", "Надприродне"],
    ["Thriller", "Трилер"],
  ]);

  function text(value) {
    return typeof value === "string" ? value.trim() : "";
  }

  function formatPublishedDate(value) {
    const raw = text(value);
    if (/^\d{4}$/.test(raw)) {
      return raw;
    }
    if (/^\d{4}-\d{2}$/.test(raw)) {
      return `${raw.slice(5, 7)}.${raw.slice(0, 4)}`;
    }
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
      return `${raw.slice(8, 10)}.${raw.slice(5, 7)}.${raw.slice(0, 4)}`;
    }
    return "";
  }

  function positiveId(value) {
    return Number.isInteger(value) && value > 0;
  }

  function list(value) {
    return Array.isArray(value) ? value : [];
  }

  const OTHER_STUDIOS_PREVIEW = 4;

  function renderTitleDetails(
    details,
    document,
    titlePath,
    studioPath = (id) => `/studios/${id}`,
    split = false,
  ) {
    if (!details || typeof details !== "object") {
      return null;
    }

    function element(tag, className, content) {
      const node = document.createElement(tag);
      if (className) {
        node.className = className;
      }
      if (content !== undefined) {
        node.textContent = content;
      }
      return node;
    }

    const section = element("section", "card title-page-details");
    const provenance =
      details.provenance && typeof details.provenance === "object" ? details.provenance : {};

    const mixedSources = Object.entries(provenance).some(
      ([field, info]) =>
        ["description", "genres", "studios", "other_studios", "format", "status", "episodes",
          "start_date", "end_date", "alternative_score"].includes(field) &&
        info && info.source && info.source !== "anilist",
    );

    function credit(field) {
      const info = provenance[field];
      if (!info || !info.source || (info.source === "anilist" && !mixedSources)) {
        return null;
      }
      const node = element("span", "source-credit");
      if (info.source === "mikai") {
        const anchor = element("a", "", "Дані: mikai.me");
        anchor.href = "https://mikai.me";
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        node.append(anchor);
        return node;
      }
      node.append(document.createTextNode("Джерело: "));
      const name = text(info.name) || text(info.source);
      let url = "";
      try {
        const parsed = new URL(info.url);
        if (parsed.protocol === "https:") {
          url = parsed.href;
        }
      } catch (_error) {
        url = "";
      }
      if (url) {
        const anchor = element("a", "", name);
        anchor.href = url;
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        node.append(anchor);
      } else {
        node.append(document.createTextNode(name));
      }
      return node;
    }

    const usedSources = new Map();
    function recordSource(field) {
      const info = provenance[field];
      if (!info || !info.source) {
        return;
      }
      const key = JSON.stringify([info.source, info.url || ""]);
      if (!usedSources.has(key)) {
        usedSources.set(key, field);
      }
    }

    function appendCredit(parent, field) {
      if (split) {
        recordSource(field);
        const info = provenance[field];
        // The overview footer carries one shared Mikai credit.
        if (!info || info.source === "anilist" || info.source === "mikai") {
          return;
        }
      }
      const node = credit(field);
      if (node) {
        parent.append(node);
      }
    }

    const description = text(details.description);
    if (description) {
      const paragraph = element("p", "title-details-description", description);
      paragraph.lang = details.description_lang === "uk" ? "uk" : "en";
      section.append(paragraph);
      appendCredit(section, "description");
    }

    const genres = list(details.genres).map(text).filter(Boolean);
    const genreNodes = [];
    if (genres.length) {
      const genreList = element("ul", "title-details-genres");
      genreList.setAttribute("aria-label", "Жанри");
      for (const genre of genres) {
        genreList.append(element("li", "", GENRES.get(genre) || genre));
      }
      const start = section.children.length;
      section.append(genreList);
      appendCredit(section, "genres");
      genreNodes.push(...Array.from(section.children).slice(start));
    }

    const facts = element("dl", "title-details-facts");
    const dates = element("dl", "title-details-facts title-details-dates");
    function addFact(label, content, field = "") {
      if (content === null || content === undefined || content === "") {
        return;
      }
      const row = element("div", "title-details-fact");
      row.dataset.field = field;
      const value = element("dd", "");
      if (typeof content === "object") {
        value.append(content);
      } else {
        value.textContent = String(content);
      }
      appendCredit(value, field);
      row.append(element("dt", "", label), value);
      if (split && (field === "start_date" || field === "end_date")) {
        dates.append(row);
      } else {
        facts.append(row);
      }
    }

    if (
      typeof details.average_score === "number" &&
      Number.isFinite(details.average_score) &&
      details.average_score >= 0 &&
      details.average_score <= 100
    ) {
      addFact("Середня оцінка", `${details.average_score} / 100`, "average_score");
    }

    const seenStudios = new Set();
    function uniqueStudios(values, field) {
      const result = [];
      const origin = provenance[field];
      const supplemental = Boolean(origin && origin.source && origin.source !== "anilist");
      for (const studio of list(values)) {
        if (!studio || !text(studio.name)) {
          continue;
        }
        if (!positiveId(studio.anilist_id) && !supplemental) {
          continue;
        }
        const key = positiveId(studio.anilist_id)
          ? studio.anilist_id
          : `external:${text(studio.name)}:${text(studio.role)}`;
        if (!seenStudios.has(key)) {
          seenStudios.add(key);
          result.push(studio);
        }
      }
      return result;
    }

    function studioList(studios, className = "title-details-list") {
      const result = element("ul", className);
      for (const studio of studios) {
        const item = element("li", "");
        if (!positiveId(studio.anilist_id)) {
          const role = text(studio.role);
          item.append(
            element(
              "span",
              "title-details-studio",
              role ? `${text(studio.name)} — ${roleLabel(role)}` : text(studio.name),
            ),
          );
          result.append(item);
          continue;
        }
        item.dataset.anilistStudioId = String(studio.anilist_id);
        const anchor = element("a", "title-details-studio", text(studio.name));
        anchor.href = studioPath(studio.anilist_id);
        anchor.dataset.link = "";
        anchor.title = `Тайтли на сайті: ${text(studio.name)}`;
        item.append(anchor);
        result.append(item);
      }
      return result;
    }

    const alternative = details.alternative_score;
    if (
      alternative &&
      typeof alternative.value === "number" &&
      Number.isFinite(alternative.value) &&
      typeof alternative.scale === "number"
    ) {
      addFact(
        "Оцінка",
        `${alternative.value.toLocaleString("uk-UA")} / ${alternative.scale}`,
        "alternative_score",
      );
    }

    const studios = uniqueStudios(details.studios, "studios");
    const otherStudios = uniqueStudios(details.other_studios, "other_studios");
    if (studios.length) {
      addFact(studios.length === 1 ? "Студія" : "Студії", studioList(studios), "studios");
    }

    addFact("Формат", FORMATS.get(details.format), "format");
    const season = SEASONS.get(details.season) || "";
    const year = positiveId(details.season_year) ? String(details.season_year) : "";
    addFact("Сезон", [season, year].filter(Boolean).join(" "), season ? "season" : "season_year");
    if (split && season && year) {
      const seasonSource = provenance.season;
      const yearSource = provenance.season_year;
      if (
        yearSource &&
        (!seasonSource ||
          seasonSource.source !== yearSource.source ||
          seasonSource.url !== yearSource.url)
      ) {
        const seasonRow = facts.children[facts.children.length - 1];
        appendCredit(seasonRow.children[1], "season_year");
      }
    }
    addFact("Статус", STATUSES.get(details.status), "status");
    if (positiveId(details.episodes)) {
      addFact("Кількість епізодів", details.episodes, "episodes");
    }
    addFact("Початок", formatPublishedDate(details.start_date), "start_date");
    addFact("Завершення", formatPublishedDate(details.end_date), "end_date");
    if (facts.children.length) {
      section.append(facts);
    }

    if (otherStudios.length && split) {
      const others = element("details", "title-details-others title-details-disclosure");
      others.append(
        element("summary", "", `Інші виробничі компанії (${otherStudios.length})`),
      );
      appendCredit(others, "other_studios");
      others.append(studioList(otherStudios, "title-details-list title-details-companies"));
      section.append(others);
    } else if (otherStudios.length) {
      const others = element("div", "title-details-others");
      others.append(element("h3", "", "Інші виробничі компанії"));
      appendCredit(others, "other_studios");
      others.append(
        studioList(
          otherStudios.slice(0, OTHER_STUDIOS_PREVIEW),
          "title-details-list title-details-companies",
        ),
      );
      if (otherStudios.length > OTHER_STUDIOS_PREVIEW) {
        const remaining = otherStudios.slice(OTHER_STUDIOS_PREVIEW);
        const more = element("details", "title-details-more");
        more.append(
          element("summary", "", `Показати ще (${remaining.length})`),
          studioList(remaining, "title-details-list title-details-companies"),
        );
        others.append(more);
      }
      section.append(others);
    }

    const relations = element("dl", "title-details-relations");
    for (const [type, label] of [
      ["PREQUEL", "Попередні сезони"],
      ["SEQUEL", "Наступні сезони"],
    ]) {
      const matching = list(details.relations).filter(
        (relation) => relation && relation.type === type && text(relation.name),
      );
      if (!matching.length) {
        continue;
      }
      const relationList = element("ul", "title-details-list");
      for (const relation of matching) {
        const item = element("li", "");
        if (positiveId(relation.title_id)) {
          const anchor = element("a", "", text(relation.name));
          anchor.href = titlePath(relation.title_id);
          anchor.dataset.link = "";
          item.append(anchor);
        } else {
          item.append(element("span", "", text(relation.name)));
        }
        relationList.append(item);
      }
      const row = element("div", "title-details-fact");
      const value = element("dd", "");
      value.append(relationList);
      const singular = type === "PREQUEL" ? "Попередній сезон" : "Наступний сезон";
      row.append(element("dt", "", matching.length === 1 ? singular : label), value);
      relations.append(row);
    }
    if (relations.children.length) {
      section.append(relations);
      if (split) {
        recordSource("relations");
      }
    }

    if (!section.children.length) {
      return null;
    }
    if (split) {
      const summary = element("div", "title-summary-details");
      const overview = element("section", "card title-page-details");
      const order = [
        "format", "season", "season_year", "status", "studios",
        "episodes", "average_score", "alternative_score",
      ];
      const sorted = [...facts.children].sort(
        (left, right) => order.indexOf(left.dataset.field) - order.indexOf(right.dataset.field),
      );
      facts.textContent = "";
      facts.append(...sorted);

      summary.append(...genreNodes);
      if (facts.children.length) {
        summary.append(facts);
      }

      const moved = new Set(summary.children);
      const remaining = Array.from(section.children).filter((child) => !moved.has(child));
      const companies = remaining.find((child) =>
        child.className.split(" ").includes("title-details-others"),
      );
      overview.append(
        ...remaining.filter((child) => child !== relations && child !== companies),
      );
      if (dates.children.length) {
        overview.append(dates);
      }
      if (relations.children.length) {
        overview.append(relations);
      }
      if (companies) {
        overview.append(companies);
      }
      if (overview.children.length) {
        overview.prepend(element("h2", "", "Про тайтл"));
      }
      const sources = [...usedSources.values()].map((field) => {
        const info = provenance[field];
        return {
          source: info.source,
          name: text(info.name) || text(info.source),
          url: info.url,
        };
      });
      return {
        summary: summary.children.length ? summary : null,
        overview: overview.children.length ? overview : null,
        sources,
      };
    }
    section.prepend(element("h2", "", "Про тайтл"));
    return section;
  }

  function renderTitleDetailParts(details, document, titlePath, studioPath) {
    return renderTitleDetails(details, document, titlePath, studioPath, true);
  }

  const ROLES = new Map([
    ["production", "Виробництво"],
    ["animation production", "Виробництво анімації"],
    ["animation studio", "Анімаційна студія"],
    ["production company", "Виробнича компанія"],
    ["producer", "Продюсер"],
    ["producers", "Продюсери"],
    ["co-production", "Спільне виробництво"],
    ["music production", "Виробництво музики"],
    ["sound production", "Виробництво звуку"],
    ["original creator", "Автор оригіналу"],
    ["original work", "Оригінальний твір"],
    ["original story", "Оригінальна історія"],
    ["broadcast", "Телемовлення"],
    ["broadcaster", "Мовник"],
    ["distribution", "Дистрибуція"],
    ["distributor", "Дистриб'ютор"],
    ["planning", "Планування"],
    ["publication", "Видавництво"],
    ["publisher", "Видавець"],
    ["sponsor", "Спонсор"],
    ["background art", "Фонове мистецтво"],
    ["music", "Музика"],
    ["in-between animation", "Проміжна анімація"],
    ["key animation", "Ключова анімація"],
    ["photography", "Зйомка"],
    ["editing", "Монтаж"],
    ["special effects", "Спецефекти"],
    ["production cooperation", "Співпраця у виробництві"],
    ["production assistance", "Допомога у виробництві"],
    ["cg production", "Виробництво комп'ютерної графіки"],
    ["3d cg", "3D-графіка"],
    ["licensing", "Ліцензування"],
    ["streaming", "Потокове мовлення"],
  ]);

  function roleLabel(role) {
    return ROLES.get(text(role).toLowerCase()) || text(role);
  }

  function genreLabel(genre) {
    return GENRES.get(genre) || genre;
  }

  const api = { renderTitleDetails, renderTitleDetailParts, roleLabel, genreLabel };
  root.MvsTitleDetails = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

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
    const description = text(details.description);
    if (description) {
      const paragraph = element("p", "title-details-description", description);
      paragraph.lang = "en";
      section.append(paragraph);
    }

    const genres = list(details.genres).map(text).filter(Boolean);
    if (genres.length) {
      const genreList = element("ul", "title-details-genres");
      genreList.setAttribute("aria-label", "Жанри");
      for (const genre of genres) {
        genreList.append(element("li", "", GENRES.get(genre) || genre));
      }
      section.append(genreList);
    }

    const facts = element("dl", "title-details-facts");
    function addFact(label, content) {
      if (content === null || content === undefined || content === "") {
        return;
      }
      const row = element("div", "title-details-fact");
      const value = element("dd", "");
      if (typeof content === "object") {
        value.append(content);
      } else {
        value.textContent = String(content);
      }
      row.append(element("dt", "", label), value);
      facts.append(row);
    }

    if (
      typeof details.average_score === "number" &&
      Number.isFinite(details.average_score) &&
      details.average_score >= 0 &&
      details.average_score <= 100
    ) {
      addFact("Середня оцінка", `${details.average_score} / 100`);
    }

    const seenStudios = new Set();
    function uniqueStudios(values) {
      const result = [];
      for (const studio of list(values)) {
        if (
          studio &&
          positiveId(studio.anilist_id) &&
          text(studio.name) &&
          !seenStudios.has(studio.anilist_id)
        ) {
          seenStudios.add(studio.anilist_id);
          result.push(studio);
        }
      }
      return result;
    }

    function studioList(studios, className = "title-details-list") {
      const result = element("ul", className);
      for (const studio of studios) {
        const item = element("li", "");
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

    const studios = uniqueStudios(details.studios);
    const otherStudios = uniqueStudios(details.other_studios);
    if (studios.length) {
      addFact(studios.length === 1 ? "Студія" : "Студії", studioList(studios));
    }

    addFact("Формат", FORMATS.get(details.format));
    const season = SEASONS.get(details.season) || "";
    const year = positiveId(details.season_year) ? String(details.season_year) : "";
    addFact("Сезон", [season, year].filter(Boolean).join(" "));
    addFact("Статус", STATUSES.get(details.status));
    if (positiveId(details.episodes)) {
      addFact("Кількість епізодів", details.episodes);
    }
    if (facts.children.length) {
      section.append(facts);
    }

    if (otherStudios.length) {
      const others = element("div", "title-details-others");
      others.append(element("h3", "", "Інші виробничі компанії"));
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
    }

    if (!section.children.length) {
      return null;
    }
    section.prepend(element("h2", "", "Про тайтл"));
    return section;
  }

  const api = { renderTitleDetails };
  root.MvsTitleDetails = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

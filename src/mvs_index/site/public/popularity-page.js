/* Aggregate popularity of stored anime. All calculations come from the popularity API. */
(function (root) {
  const DIMENSIONS = [
    ["format", "Формат"],
    ["status", "Статус виходу"],
    ["genre", "Жанр"],
    ["season", "Сезон"],
    ["year", "Рік"],
    ["studio", "Основна студія"],
  ];
  const LABELS = {
    format: {
      TV: "Телесеріал",
      TV_SHORT: "Короткий телесеріал",
      MOVIE: "Фільм",
      SPECIAL: "Спецвипуск",
      OVA: "OVA",
      ONA: "ONA",
      MUSIC: "Музичне відео",
    },
    status: {
      FINISHED: "Завершено",
      RELEASING: "Виходить",
      NOT_YET_RELEASED: "Ще не вийшло",
      CANCELLED: "Скасовано",
      HIATUS: "На перерві",
    },
    season: { WINTER: "Зима", SPRING: "Весна", SUMMER: "Літо", FALL: "Осінь" },
    genre: {
      Action: "Екшн",
      Adventure: "Пригоди",
      Comedy: "Комедія",
      Drama: "Драма",
      Ecchi: "Етті",
      Fantasy: "Фентезі",
      Horror: "Жахи",
      "Mahou Shoujo": "Дівчата-чарівниці",
      Mecha: "Меха",
      Music: "Музика",
      Mystery: "Детектив",
      Psychological: "Психологічне",
      Romance: "Романтика",
      "Sci-Fi": "Наукова фантастика",
      "Slice of Life": "Повсякденність",
      Sports: "Спорт",
      Supernatural: "Надприродне",
      Thriller: "Трилер",
    },
  };
  const UNAVAILABLE = "Немає даних";
  const DAY_MS = 86400000;
  const SVG = "http://www.w3.org/2000/svg";

  function element(tag, className = "", text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgElement(tag, attributes = {}, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [key, value] of Object.entries(attributes)) {
      node.setAttribute(key, String(value));
    }
    if (text !== undefined) node.textContent = String(text);
    return node;
  }

  function present(value) {
    return value !== null && value !== undefined && Number.isFinite(Number(value));
  }

  function number(value, digits = 0) {
    if (!present(value)) return UNAVAILABLE;
    return Number(value).toLocaleString("uk-UA", { maximumFractionDigits: digits });
  }

  function signed(value, digits = 0) {
    if (!present(value)) return UNAVAILABLE;
    const formatted = number(Math.abs(Number(value)), digits);
    if (Number(value) > 0) return `+${formatted}`;
    if (Number(value) < 0) return `−${formatted}`;
    return formatted;
  }

  function timestamp(day) {
    return Date.parse(`${day}T00:00:00Z`);
  }

  function formatDay(day, short = false) {
    const value = timestamp(day);
    if (!Number.isFinite(value)) return String(day || "");
    return new Date(value).toLocaleDateString("uk-UA", {
      day: "numeric",
      month: short ? "short" : "long",
      ...(short ? {} : { year: "numeric" }),
      timeZone: "UTC",
    });
  }

  function categoryLabel(dimension, category) {
    if (category.unknown) return "Невідомо";
    const labels = LABELS[dimension];
    return labels && Object.prototype.hasOwnProperty.call(labels, category.label)
      ? labels[category.label]
      : category.label;
  }

  function changeClass(value) {
    if (!present(value) || Number(value) === 0) return "";
    return Number(value) > 0 ? "up" : "down";
  }

  function button(text, className, action, focusKey) {
    const node = element("button", className, text);
    node.type = "button";
    if (focusKey) node.dataset.focus = focusKey;
    node.addEventListener("click", action);
    return node;
  }

  function section(title, className = "") {
    const node = element("section", `card pop-card ${className}`.trim());
    if (title) node.append(element("h2", "", title));
    return node;
  }

  function badges(point) {
    const wrap = element("span", "pop-badges");
    if (point.provisional) {
      wrap.append(element("span", "pop-badge", "Попередні дані"));
    }
    if (point.partial) {
      wrap.append(element("span", "pop-badge pop-badge-partial", "Часткові дані"));
    }
    return wrap;
  }

  class PopularityChart {
    constructor(history, selectedDay, onSelect) {
      this.history = history;
      this.selectedDay = selectedDay;
      this.onSelect = onSelect;
      this.host = element("div", "pop-chart");
      this.observer = null;
      this.width = 0;
    }

    mount() {
      this.draw();
      if (typeof ResizeObserver !== "undefined") {
        this.observer = new ResizeObserver(() => {
          const width = Math.floor(this.host.getBoundingClientRect().width);
          if (width && width !== this.width) this.draw();
        });
        this.observer.observe(this.host);
      }
    }

    destroy() {
      if (this.observer) this.observer.disconnect();
      this.observer = null;
    }

    draw() {
      const history = this.history;
      if (!history.length) return;
      const width = Math.max(260, Math.floor(this.host.getBoundingClientRect().width || 640));
      this.width = width;
      const height = width < 520 ? 250 : 320;
      const left = width < 520 ? 54 : 76;
      const right = 22;
      const top = 20;
      const bottom = 42;
      const plotWidth = width - left - right;
      const plotHeight = height - top - bottom;

      const values = history.map((point) => Number(point.total));
      const minimum = Math.min(...values);
      const maximum = Math.max(...values);
      const padding = maximum > minimum
        ? (maximum - minimum) * 0.12
        : Math.max(Math.abs(maximum) * 0.05, 1);
      const low = Math.max(0, minimum - padding);
      const high = maximum + padding;
      const first = timestamp(history[0].day);
      const last = timestamp(history[history.length - 1].day);
      const x = (day) => last === first
        ? left + plotWidth / 2
        : left + ((timestamp(day) - first) / (last - first)) * plotWidth;
      const y = (value) => top + (1 - (Number(value) - low) / (high - low)) * plotHeight;

      const svg = svgElement("svg", {
        viewBox: `0 0 ${width} ${height}`,
        width,
        height,
        role: "group",
        "aria-label": "Графік сумарної кількості записів у списках AniList за збереженими днями",
      });
      const compact = new Intl.NumberFormat("uk-UA", {
        notation: "compact",
        maximumFractionDigits: 2,
      });
      for (let index = 0; index <= 4; index += 1) {
        const value = low + ((high - low) * index) / 4;
        const position = y(value);
        svg.append(svgElement("line", {
          x1: left, x2: width - right, y1: position, y2: position, class: "pop-gridline",
        }));
        svg.append(svgElement("text", {
          x: left - 8, y: position + 4, "text-anchor": "end", class: "pop-axis",
        }, compact.format(value)));
      }

      let path = "";
      history.forEach((point, index) => {
        const connected = index > 0
          && timestamp(point.day) - timestamp(history[index - 1].day) === DAY_MS;
        path += `${connected ? "L" : "M"}${x(point.day).toFixed(2)},${y(point.total).toFixed(2)} `;
      });
      svg.append(svgElement("path", { d: path.trim(), class: "pop-line" }));

      const slots = width < 420 ? 3 : width < 720 ? 5 : 8;
      const labelIndexes = new Set();
      if (history.length <= slots) {
        history.forEach((_, index) => labelIndexes.add(index));
      } else {
        for (let index = 0; index < slots; index += 1) {
          labelIndexes.add(Math.round((index * (history.length - 1)) / (slots - 1)));
        }
      }
      // Avoid overlapping labels when stored dates are unevenly spaced.
      const accepted = [];
      const minimumGap = width < 520 ? 62 : 76;
      const ordered = [...labelIndexes].sort((a, b) => a - b);
      for (const index of ordered) {
        const position = x(history[index].day);
        if (accepted.length && position - accepted[accepted.length - 1].position < minimumGap) {
          if (index === history.length - 1 && accepted.length > 1) {
            accepted.pop();
          } else {
            continue;
          }
        }
        accepted.push({ index, position });
      }
      for (const { index, position } of accepted) {
        let anchor = "middle";
        if (history.length > 1 && index === 0) anchor = "start";
        if (history.length > 1 && index === history.length - 1) anchor = "end";
        svg.append(svgElement("text", {
          x: position,
          y: height - 14,
          "text-anchor": anchor,
          class: "pop-axis",
        }, formatDay(history[index].day, true)));
      }

      history.forEach((point) => {
        const selected = point.day === this.selectedDay;
        const group = svgElement("g", {
          class: `pop-point${selected ? " selected" : ""}`,
          "data-day": point.day,
        });
        const description = `${formatDay(point.day)}: ${number(point.total)} записів у списках AniList; тайтлів: ${number(point.title_count)}`;
        group.append(svgElement("title", {}, description));
        group.append(svgElement("circle", {
          cx: x(point.day), cy: y(point.total), r: 14, class: "pop-point-hit",
        }));
        group.append(svgElement("circle", {
          cx: x(point.day),
          cy: y(point.total),
          r: selected ? 6.5 : 4.5,
          class: "pop-point-dot",
        }));
        group.addEventListener("click", () => this.onSelect(point.day));
        svg.append(group);
      });
      this.host.replaceChildren(svg);
    }
  }

  class PopularityTable {
    constructor(caption, columns) {
      this.caption = caption;
      this.columns = columns;
    }

    render(rows) {
      const wrapper = element("div", "pop-table-wrap");
      wrapper.tabIndex = 0;
      wrapper.setAttribute("role", "region");
      wrapper.setAttribute("aria-label", this.caption);
      const table = element("table", "pop-table");
      table.setAttribute("role", "table");
      const caption = element("caption", "pop-sr-only", this.caption);
      table.append(caption);
      const head = element("thead");
      head.setAttribute("role", "rowgroup");
      const header = element("tr");
      header.setAttribute("role", "row");
      for (const column of this.columns) {
        const th = element("th", "", column);
        th.scope = "col";
        th.setAttribute("role", "columnheader");
        header.append(th);
      }
      head.append(header);
      const body = element("tbody");
      body.setAttribute("role", "rowgroup");
      for (const row of rows) {
        const tr = element("tr");
        tr.setAttribute("role", "row");
        if (row.selected) tr.className = "selected";
        row.cells.forEach((cell, index) => {
          const node = element(index === 0 ? "th" : "td");
          node.setAttribute("role", index === 0 ? "rowheader" : "cell");
          if (index === 0) node.scope = "row";
          const content = element("div", "pop-cell");
          if (index > 0) {
            const label = element("span", "pop-cell-label", this.columns[index]);
            label.setAttribute("aria-hidden", "true");
            content.append(label);
          }
          const value = element("div", "pop-cell-value");
          if (cell instanceof Node) value.append(cell);
          else value.textContent = cell === null || cell === undefined ? UNAVAILABLE : String(cell);
          content.append(value);
          node.append(content);
          tr.append(node);
        });
        body.append(tr);
      }
      table.append(head, body);
      wrapper.append(table);
      return wrapper;
    }
  }

  class PopularityPage {
    constructor(ui) {
      this.ui = ui;
      this.generation = 0;
      this.controller = null;
      this.chart = null;
    }

    stop() {
      this.generation += 1;
      if (this.controller) this.controller.abort();
      this.controller = null;
      if (this.chart) this.chart.destroy();
      this.chart = null;
    }

    async render(view) {
      this.stop();
      const params = new URLSearchParams(location.search);
      this.filters = {};
      for (const [key] of DIMENSIONS) {
        if (params.get(key)) this.filters[key] = params.get(key);
      }
      this.day = params.get("day") || "";
      this.breakdown = "format";
      this.showAllDays = false;
      this.data = null;
      this.selects = {};

      const page = element("div", "popularity-page");
      this.page = page;
      const intro = element("section", "pop-intro");
      const introText = element("div");
      introText.append(
        element("h1", "", "Індекс популярності аніме"),
        element(
          "p",
          "",
          "Сума популярності збережених аніме на AniList за один день. Популярність — кількість користувачів, які додали тайтл до свого списку. Кожен тайтл і кожен окремий сезон враховуються один раз.",
        ),
      );
      this.headline = element("div", "pop-headline");
      intro.append(introText, this.headline);

      const filterCard = section("Фільтри", "pop-filter-card");
      this.filterGrid = element("div", "pop-filters");
      this.daySelect = this.selectControl("day", "День (UTC)");
      this.daySelect.addEventListener("change", () => {
        this.day = this.daySelect.value;
        this.update();
      });
      for (const [key, label] of DIMENSIONS) {
        const select = this.selectControl(key, label);
        this.selects[key] = select;
        select.addEventListener("change", () => {
          if (select.value) this.filters[key] = select.value;
          else delete this.filters[key];
          this.update();
        });
      }
      const actions = element("div", "pop-filter-actions");
      this.metadataNote = element(
        "p",
        "muted",
        "Фільтри та розподіли за всі дні, зокрема історичні, використовують поточні метадані тайтлів. Оцінки та кількість епізодів також узято з останніх збережених відомостей.",
      );
      this.resetButton = button("Скинути фільтри", "pop-button", () => this.reset(), "reset");
      actions.append(this.metadataNote, this.resetButton);
      filterCard.append(this.filterGrid, actions);

      this.notice = element("div", "pop-notice");
      this.notice.setAttribute("role", "status");
      this.notice.setAttribute("aria-live", "polite");
      this.content = element("div", "pop-content");
      page.append(intro, filterCard, this.notice, this.content);
      view.append(page);

      this.ui.readStatus().then((status) => {
        if (this.page === page && page.isConnected) this.ui.setUpdated(status);
      }).catch(() => {});
      await this.load();
    }

    selectControl(key, label) {
      const wrap = element("div", "pop-field");
      const id = `popularity-${key}`;
      const caption = element("label", "", label);
      caption.htmlFor = id;
      const select = element("select");
      select.id = id;
      select.name = key;
      wrap.append(caption, select);
      this.filterGrid.append(wrap);
      return select;
    }

    reset() {
      this.filters = {};
      this.day = "";
      this.update();
    }

    update() {
      const params = this.params();
      const query = params.toString();
      history.replaceState({}, "", `${location.pathname}${query ? `?${query}` : ""}`);
      this.load();
    }

    params() {
      const params = new URLSearchParams();
      if (this.day) params.set("day", this.day);
      for (const [key] of DIMENSIONS) {
        if (this.filters[key]) params.set(key, this.filters[key]);
      }
      return params;
    }

    async load() {
      this.generation += 1;
      const generation = this.generation;
      if (this.controller) this.controller.abort();
      this.controller = new AbortController();
      const query = this.params().toString();
      const active = document.activeElement;
      const focusKey = this.content.contains(active) ? active.dataset.focus : null;
      const scrollY = window.scrollY;
      const hadContent = this.content.childElementCount > 0;
      this.content.setAttribute("aria-busy", "true");
      this.notice.replaceChildren(element("p", "muted", "Завантаження…"));
      // Remove previous results so they cannot be mistaken for the new selection.
      this.clearContent();
      this.headline.replaceChildren();
      try {
        const response = await fetch(`/api/v1/popularity${query ? `?${query}` : ""}`, {
          cache: "no-store",
          signal: this.controller.signal,
        });
        if (!response.ok) throw new Error("unavailable");
        const data = await response.json();
        if (generation !== this.generation) return;
        this.data = data;
        this.fillControls(data);
        this.notice.replaceChildren();
        this.paint();
        if (hadContent) {
          window.scrollTo(0, scrollY);
        }
        if (focusKey && (document.activeElement === document.body || !document.activeElement)) {
          const restored = [...this.content.querySelectorAll("[data-focus]")]
            .find((node) => node.dataset.focus === focusKey);
          const dimension = focusKey.startsWith("group-") ? focusKey.split("-")[1] : null;
          const target = restored || (dimension && this.selects[dimension]);
          if (target) target.focus({ preventScroll: true });
        }
        const selected = data.selected;
        this.notice.append(element(
          "span",
          "pop-sr-only",
          selected
            ? `Показано ${formatDay(selected.day)}, тайтлів: ${number(selected.statistics.title_count)}.`
            : "Немає даних для вибраних умов.",
        ));
      } catch (error) {
        if (generation !== this.generation || error.name === "AbortError") return;
        this.notice.replaceChildren();
        const errorCard = section("");
        errorCard.append(
          element("p", "", "Не вдалося отримати індекс популярності аніме."),
          button("Спробувати ще раз", "pop-button", () => this.load(), "retry"),
        );
        if (this.day || Object.keys(this.filters).length) {
          errorCard.append(button("Скинути вибір", "pop-button", () => this.reset(), "error-reset"));
        }
        this.content.append(errorCard);
      } finally {
        if (generation === this.generation) {
          this.content.setAttribute("aria-busy", "false");
        }
      }
    }

    clearContent() {
      if (this.chart) this.chart.destroy();
      this.chart = null;
      this.content.replaceChildren();
    }

    fillSelect(select, options, value) {
      const nodes = options.map(([key, label]) => {
        const option = element("option", "", label);
        option.value = key;
        return option;
      });
      select.replaceChildren(...nodes);
      select.value = value;
    }

    fillControls(data) {
      const days = [...data.available_days].reverse();
      const dayOptions = days.map((day) => [day, formatDay(day)]);
      if (this.day && !days.includes(this.day)) {
        dayOptions.unshift([this.day, `${formatDay(this.day)} — немає даних`]);
      }
      if (!dayOptions.length) dayOptions.push(["", "Немає збережених днів"]);
      this.fillSelect(this.daySelect, dayOptions, data.selected_day || "");
      this.daySelect.disabled = !data.available_days.length && !this.day;

      for (const [key] of DIMENSIONS) {
        const categories = data.filter_options[key] || [];
        const options = [["", "Усі"]];
        for (const category of categories) {
          options.push([category.key, categoryLabel(key, category)]);
        }
        const selected = this.filters[key] || "";
        if (selected && !categories.some((category) => category.key === selected)) {
          options.push([selected, selected === "__unknown__" ? "Невідомо" : selected]);
        }
        this.fillSelect(this.selects[key], options, selected);
      }
      this.resetButton.disabled = !Object.keys(this.filters).length && !this.day;
    }

    selectDay(day) {
      if (!this.data) return;
      this.day = day === this.data.latest_day ? "" : day;
      this.update();
    }

    applyFilter(dimension, key) {
      this.filters[dimension] = key;
      this.update();
    }

    paint() {
      const data = this.data;
      this.clearContent();
      if (!data.available_days.length) {
        this.headline.append(element("p", "pop-headline-empty", "Збережених даних ще немає"));
        const empty = section("");
        empty.append(element(
          "p",
          "empty-line",
          "Знімків популярності аніме ще немає. Індекс з’явиться після збереження першого знімка.",
        ));
        this.content.append(empty);
        return;
      }

      const selected = data.selected;
      if (!selected) {
        this.headline.append(
          element("p", "pop-headline-empty", UNAVAILABLE),
          element("p", "", `${formatDay(data.selected_day)} (UTC)`),
        );
        const empty = section("");
        empty.append(element(
          "p",
          "empty-line",
          `За ${formatDay(data.selected_day)} немає збережених даних про популярність аніме для вибраних умов.`,
        ));
        if (data.latest_coverage) {
          empty.append(element("p", "muted", this.coverageText(data.latest_coverage)));
        }
        empty.append(button("Скинути фільтри й показати всі аніме", "pop-button", () => this.reset()));
        this.content.append(empty);
        if (data.history.length) {
          this.content.append(this.chartSection(data));
          this.content.append(this.historySection(data));
        }
        this.content.append(this.contextSection(data));
        return;
      }

      const stats = selected.statistics;
      const dateLine = element("div", "pop-date-line");
      dateLine.append(element("span", "", `${formatDay(selected.day)} (UTC)`), badges(selected));
      this.headline.append(
        dateLine,
        element("div", "pop-total", number(stats.total)),
        element("div", "pop-unit", "записів у списках AniList"),
      );

      const overview = section("Показники за вибраний день");
      if (selected.provisional) {
        overview.append(element(
          "p",
          "pop-status-note",
          "Поточний день за UTC ще триває, тому його дані можуть змінитися.",
        ));
      }
      if (selected.partial) {
        overview.append(element(
          "p",
          "pop-status-note",
          "Збір даних за цей день завершився з помилкою або не повністю. Показано збережені значення.",
        ));
      }
      const grid = element("dl", "pop-stats");
      const count = stats.title_count;
      let coverage = "";
      if (data.latest_coverage) {
        coverage = this.coverageText(data.latest_coverage);
      } else {
        coverage = `Раніше зафіксованих тайтлів без знімка за цей день: ${number(selected.previously_seen_missing_count)}. Історичний розмір усього каталогу невідомий.`;
      }
      this.addStat(grid, "Кількість тайтлів", number(count), coverage);
      this.addStat(
        grid,
        "Сума відомих кількостей епізодів",
        number(stats.known_episodes),
        `Кількість епізодів відома для ${number(stats.episodes_title_count)} із ${number(count)} тайтлів`,
      );
      this.addStat(
        grid,
        "Середня оцінка",
        present(stats.average_score) ? `${number(stats.average_score, 2)} / 100` : UNAVAILABLE,
        `Зважена за популярністю: ${present(stats.weighted_average_score) ? `${number(stats.weighted_average_score, 2)} / 100` : UNAVAILABLE}. Оцінки відомі для ${number(stats.scored_title_count)} із ${number(count)} тайтлів`,
      );
      this.addStat(
        grid,
        "Медіана популярності тайтла",
        number(stats.median, 2),
        `Середнє значення: ${number(stats.mean, 2)}`,
      );
      this.addStat(
        grid,
        "Активність AniList (тренди)",
        number(selected.trending),
        `Дані за цей день є для ${number(selected.trending_title_count)} із ${number(count)} тайтлів`,
      );
      overview.append(
        grid,
        element(
          "p",
          "muted pop-note",
          `Епізоди та оцінки за ${formatDay(selected.day)} розраховано за поточними метаданими.`,
        ),
      );

      this.content.append(
        overview,
        this.chartSection(data),
        this.changeSection(selected),
        this.breakdownSection(data),
        this.historySection(data),
        this.contextSection(data),
      );
    }

    coverageText(coverage) {
      return `Зараз збережено аніме за цими фільтрами: ${number(coverage.stored_title_count)}. Без знімка за цей день: ${number(coverage.missing_title_count)}.`;
    }

    addStat(grid, label, value, detail) {
      const item = element("div", "pop-stat");
      const definition = element("dd");
      definition.append(
        element("span", `pop-stat-value${value === UNAVAILABLE ? " unavailable" : ""}`, value),
        element("span", "pop-stat-detail", detail),
      );
      item.append(element("dt", "", label), definition);
      grid.append(item);
    }

    chartSection(data) {
      const card = section("Динаміка популярності");
      card.append(element(
        "p",
        "muted",
        "Кожна точка — сума за збережений день (UTC). Дні без даних залишаються проміжками. Натисніть на точку, щоб вибрати день.",
      ));
      this.chart = new PopularityChart(data.history, data.selected_day, (day) => this.selectDay(day));
      card.append(this.chart.host);
      this.chart.mount();
      return card;
    }

    comparableText(change) {
      if (!change) return UNAVAILABLE;
      if (change.comparable_count === 0) return "Немає спільних тайтлів";
      return signed(change.comparable);
    }

    changeSection(selected) {
      const card = section("З чого складається зміна");
      const change = selected.change;
      if (!change) {
        card.append(element(
          "p",
          "empty-line",
          `${formatDay(selected.day)} — перший збережений день для цього вибору. Попереднього дня для порівняння немає.`,
        ));
        return card;
      }
      card.append(element(
        "p",
        "pop-comparison",
        `Порівняння: ${formatDay(change.previous_day)} → ${formatDay(change.day)} (UTC)`,
      ));
      const main = element("div", "pop-comparable");
      main.append(
        element("span", "", "Зміна популярності тих самих тайтлів"),
        element("strong", changeClass(change.comparable), this.comparableText(change)),
      );
      const percent = present(change.comparable_percent)
        ? `${signed(change.comparable_percent, 2)}% відносно ${formatDay(change.previous_day)}`
        : "Відсоток недоступний, оскільки попередня сума спільних тайтлів дорівнює нулю";
      main.append(element(
        "span",
        "muted",
        `Спільних тайтлів: ${number(change.comparable_count)}. ${percent.replace(/\.?$/, ".")}`,
      ));
      card.append(main);

      const list = element("dl", "pop-changes");
      const rows = [
        ["Ті самі тайтли", change.comparable, change.comparable_count, "Тайтли, що є в обох знімках."],
        ["Тайтли, що з’явилися", change.entering, change.entering_count, "Включно з тайтлами, які повернулися після перерви."],
        ["Тайтли, що вибули", change.leaving, change.leaving_count, "Тайтли, які були в попередньому знімку й відсутні у вибраному."],
        ["Загальна зміна", change.total, null, "Сума трьох складових."],
      ];
      for (const [label, value, count, detail] of rows) {
        const row = element("div", count === null ? "pop-change-total" : "");
        const term = element("dt");
        term.append(element("span", "", label), element("small", "muted", detail));
        const definition = element("dd");
        definition.append(element("strong", changeClass(value), signed(value)));
        if (count !== null) {
          definition.append(element("small", "muted", `Тайтлів: ${number(count)}`));
        }
        row.append(term, definition);
        list.append(row);
      }
      card.append(list);
      return card;
    }

    breakdownSection(data) {
      const card = section("Розподіл аніме");
      card.append(element(
        "p",
        "pop-metadata",
        `Розподіл за ${formatDay(data.selected.day)} згруповано за поточними метаданими.`,
      ));
      const controls = element("div", "pop-breakdown-controls");
      controls.setAttribute("role", "group");
      controls.setAttribute("aria-label", "Групування аніме");
      const body = element("div", "pop-breakdown-body");

      const paint = () => {
        for (const control of controls.children) {
          const active = control.dataset.dimension === this.breakdown;
          control.classList.toggle("active", active);
          control.setAttribute("aria-pressed", active ? "true" : "false");
        }
        const breakdown = data.breakdowns.find((item) => item.dimension === this.breakdown);
        body.replaceChildren();
        if (!breakdown) return;
        const label = DIMENSIONS.find(([key]) => key === this.breakdown)[1];
        body.append(element(
          "p",
          "muted",
          breakdown.overlapping
            ? "Один тайтл може належати до кількох груп, тому суми груп перетинаються. Натисніть на групу, щоб застосувати фільтр."
            : "Кожен тайтл належить до однієї групи. Натисніть на групу, щоб застосувати фільтр.",
        ));
        const maximum = Math.max(...breakdown.groups.map((group) => Number(group.statistics.total)), 0);
        const rows = breakdown.groups.map((group) => {
          const stats = group.statistics;
          const name = element("div", "pop-group");
          name.append(button(
            categoryLabel(breakdown.dimension, group.category),
            "pop-group-button",
            () => this.applyFilter(breakdown.dimension, group.category.key),
            `group-${breakdown.dimension}-${group.category.key}`,
          ));
          const track = element("div", "pop-bar");
          track.setAttribute("aria-hidden", "true");
          const fill = element("span");
          fill.style.width = `${maximum > 0 ? Math.max(0, Number(stats.total) / maximum * 100) : 0}%`;
          track.append(fill);
          name.append(track);
          return {
            cells: [
              name,
              number(stats.total),
              number(stats.title_count),
              number(stats.median, 2),
              this.withCoverage(number(stats.known_episodes), stats.episodes_title_count, stats.title_count),
              this.withCoverage(number(stats.average_score, 2), stats.scored_title_count, stats.title_count),
              number(stats.weighted_average_score, 2),
            ],
          };
        });
        body.append(new PopularityTable(`Розподіл: ${label}`, [
          label,
          "Записи в списках AniList",
          "Тайтли",
          "Медіана",
          "Відомі епізоди",
          "Середня оцінка",
          "Зважена оцінка",
        ]).render(rows));
      };

      for (const [key, label] of DIMENSIONS) {
        const control = button(label, "pop-button", () => {
          this.breakdown = key;
          paint();
        }, `breakdown-${key}`);
        control.dataset.dimension = key;
        controls.append(control);
      }
      card.append(controls, body);
      paint();
      return card;
    }

    withCoverage(value, known, total) {
      const wrap = element("div");
      wrap.append(
        element("div", "", value),
        element("small", "muted", `Тайтлів: ${number(known)} із ${number(total)}`),
      );
      return wrap;
    }

    historySection(data) {
      const card = section("Збережені дні");
      const points = [...data.history].reverse();
      const limit = 30;
      const visible = this.showAllDays ? points : points.slice(0, limit);
      const rows = visible.map((point) => {
        const day = element("div", "pop-history-day");
        const control = button(
          formatDay(point.day),
          "pop-group-button",
          () => this.selectDay(point.day),
          `day-${point.day}`,
        );
        if (point.day === data.selected_day) control.setAttribute("aria-current", "date");
        day.append(control, badges(point));
        const change = point.change;
        return {
          selected: point.day === data.selected_day,
          cells: [
            day,
            number(point.total),
            number(point.title_count),
            change ? formatDay(change.previous_day) : "Перший день",
            change ? this.comparableText(change) : "—",
            change ? signed(change.entering) : "—",
            change ? signed(change.leaving) : "—",
            change ? signed(change.total) : "—",
          ],
        };
      });
      card.append(new PopularityTable("Історія індексу популярності аніме", [
        "День (UTC)",
        "Записи в списках AniList",
        "Тайтли",
        "Попередній день",
        "Ті самі тайтли",
        "З’явилися",
        "Вибули",
        "Загальна зміна",
      ]).render(rows));
      if (points.length > limit) {
        card.append(button(
          this.showAllDays ? "Показати останні 30 днів" : `Показати всі збережені дні (${number(points.length)})`,
          "pop-button pop-more",
          () => {
            this.showAllDays = !this.showAllDays;
            const replacement = this.historySection(data);
            card.replaceWith(replacement);
            const more = replacement.querySelector(".pop-more");
            if (more) more.focus({ preventScroll: true });
          },
        ));
      }
      return card;
    }

    contextSection(data) {
      const card = section("Поточний контекст");
      card.append(element(
        "p",
        "muted",
        "Поточні збережені дані для всіх аніме, що відповідають фільтрам. Вони не залежать від вибраного дня.",
      ));
      const grid = element("dl", "pop-stats pop-context");
      this.addStat(
        grid,
        "Майбутні виходи епізодів",
        number(data.current_context.upcoming_episode_airings),
        "Збережені заплановані виходи епізодів",
      );
      this.addStat(
        grid,
        "Новини про аніме",
        number(data.current_context.matched_news_articles),
        "Окремі статті, у заголовках яких згадано ці тайтли",
      );
      card.append(grid);
      return card;
    }
  }

  const api = { PopularityPage, PopularityChart, number, signed, categoryLabel };
  root.MvsPopularity = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

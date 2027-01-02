/* Homepage preview and page for observed changes in stored anime interest. */
(function (root) {
  const model = typeof module !== "undefined" && module.exports
    ? require("./interest-changes-model.js")
    : root.MvsInterestModel;
  const { METRICS, InterestHistory, InterestComparison } = model;
  const PAGE_SIZE = 5;
  const PREVIEW_MOBILE_SIZE = 3;
  const MAX_COMPARE = 3;
  const SVG = "http://www.w3.org/2000/svg";
  const MONTHS = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
  ];
  const SERIES_STYLES = [
    { color: "#222262", dash: "", marker: "circle" },
    { color: "#b45309", dash: "8 5", marker: "square" },
    { color: "#0f766e", dash: "2 5", marker: "diamond" },
  ];
  const STORED_POSTER = /^\/posters\/(?:[1-9][0-9]*|(?:tmdb|tvmaze)-[1-9][0-9]*-(?:tv|movie|show)-[1-9][0-9]*-[1-9][0-9]*)\.(jpg|jpeg|png|webp)$/;

  function element(tag, className = "", text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgElement(tag, attributes = {}, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
    if (text !== undefined) node.textContent = String(text);
    return node;
  }

  function button(text, className, action, focusKey) {
    const node = element("button", className, text);
    node.type = "button";
    if (focusKey) node.dataset.interestFocus = focusKey;
    node.addEventListener("click", action);
    return node;
  }

  function number(value) {
    if (value === null || value === undefined) return "Немає даних";
    return Number(value).toLocaleString("uk-UA", { maximumFractionDigits: 2 });
  }

  function signed(value) {
    if (value === null || value === undefined) return "Немає даних";
    if (value > 0) return `+${number(value)}`;
    if (value < 0) return `−${number(Math.abs(value))}`;
    return "0";
  }

  function dayLabel(day, withYear = false) {
    const [year, month, date] = day.split("-").map(Number);
    return `${date} ${MONTHS[month - 1]}${withYear ? ` ${year}` : ""}`;
  }

  function rangeLabel(start, end) {
    if (start === end) return dayLabel(end, true);
    const differentYears = start.slice(0, 4) !== end.slice(0, 4);
    return `${dayLabel(start, differentYears)} → ${dayLabel(end, true)}`;
  }

  function shortDay(day) {
    return `${day.slice(8, 10)}.${day.slice(5, 7)}`;
  }

  function tone(value) {
    if (value > 0) return "interest-up";
    if (value < 0) return "interest-down";
    return "";
  }

  function changeNode(value, className = "interest-change") {
    const node = element("strong", `${className} ${tone(value)}`.trim());
    if (value !== 0) {
      const arrow = element("span", "interest-arrow", value > 0 ? "↑" : "↓");
      arrow.setAttribute("aria-hidden", "true");
      node.append(arrow, " ");
    }
    node.append(document.createTextNode(signed(value)));
    return node;
  }

  function percentageText(entry) {
    if (!entry.comparable) return "";
    if (entry.startValue === 0) return "Попереднє значення — 0, відсоток не обчислюється";
    return `Зміна: ${signed(entry.percentage)}%`;
  }

  function poster(title, className = "", fallback = "Немає постера") {
    const wrap = element("span", `interest-poster ${className}`.trim());
    const placeholder = () => {
      wrap.replaceChildren(element("span", "interest-poster-empty", fallback));
    };
    if (STORED_POSTER.test(title.posterUrl || "")) {
      const image = element("img");
      image.src = title.posterUrl;
      image.alt = "";
      image.dataset.posterName = title.name;
      image.loading = "lazy";
      image.decoding = "async";
      image.width = 48;
      image.height = 68;
      image.addEventListener("error", placeholder);
      wrap.append(image);
    } else {
      placeholder();
    }
    return wrap;
  }

  function groupedDays(days) {
    const groups = [];
    for (const day of days) {
      const last = groups[groups.length - 1];
      if (last && model.shiftDay(last.end, 1) === day) last.end = day;
      else groups.push({ start: day, end: day });
    }
    return groups.map((group) => group.start === group.end
      ? dayLabel(group.start)
      : `${dayLabel(group.start)} – ${dayLabel(group.end)}`).join(", ");
  }

  function niceStep(raw) {
    if (raw <= 0) return 1;
    const exponent = Math.floor(Math.log10(raw));
    const fraction = raw / (10 ** exponent);
    const factor = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10;
    return factor * (10 ** exponent);
  }

  function errorNotice(retry) {
    const error = element("div", "interest-error");
    error.setAttribute("role", "alert");
    error.append(
      element("p", "", "Не вдалося отримати збережену історію аніме."),
      button("Спробувати ще раз", "interest-button", retry, "retry"),
    );
    return error;
  }

  function summaryNotice(result, today, partialDays) {
    const wrap = element("div", "interest-summary");
    const line = element("div", "interest-date-line");
    line.append(
      element("span", "interest-dates", `${rangeLabel(result.start, result.end)} · дані AniList`),
      element("span", "interest-count", `Можна порівняти: ${number(result.comparableCount)} із ${number(result.total)} тайтлів`),
    );
    wrap.append(line);
    if (result.start === today || result.end === today) {
      wrap.append(element(
        "p",
        "interest-notice",
        `${dayLabel(today)} — попередні дані: поточний день за UTC ще триває, і наступний збір може їх оновити.`,
      ));
    }
    const partial = [...partialDays]
      .filter((day) => day >= result.start && day <= result.end)
      .sort();
    if (partial.length) {
      wrap.append(element(
        "p",
        "interest-notice",
        `Частковий збір даних: ${groupedDays(partial)}. Для деяких тайтлів значення можуть бути відсутні.`,
      ));
    }
    return wrap;
  }

  function internalLink(href, className, text) {
    const anchor = element("a", className, text);
    anchor.href = href;
    anchor.dataset.link = "";
    return anchor;
  }

  class InterestChangesPreview {
    constructor({ history, reload, pagePath }) {
      this.history = history;
      this.reload = reload;
      this.pagePath = pagePath;
      this.destroyed = false;
      this.root = element("section", "card home-card interest-changes interest-preview");
      this.root.id = "interest-changes";
      this.root.setAttribute("aria-labelledby", "interest-changes-heading");
      this.render();
    }

    destroy() {
      this.destroyed = true;
    }

    async retry() {
      this.root.querySelector(".interest-error")?.replaceChildren(element("p", "", "Завантаження…"));
      this.root.setAttribute("aria-busy", "true");
      try {
        this.history = await this.reload();
      } catch (_error) {
        this.history = null;
      }
      if (this.destroyed) return;
      this.root.setAttribute("aria-busy", "false");
      this.render();
      const target = this.root.querySelector('[data-interest-focus="retry"]')
        || this.root.querySelector("#interest-changes-heading");
      if (target) target.focus({ preventScroll: true });
    }

    render() {
      const header = element("div", "home-card-header");
      const heading = element("h2", "", "Зростання інтересу");
      heading.id = "interest-changes-heading";
      heading.tabIndex = -1;
      const more = internalLink(this.pagePath, "home-more interest-preview-link", "Усі →");
      more.setAttribute("aria-label", "Усі зміни інтересу та порівняння");
      more.title = "Усі зміни інтересу та порівняння";
      header.append(heading, more);
      this.root.replaceChildren(header);

      const payload = this.history;
      if (!payload || !Array.isArray(payload.items)) {
        this.root.append(errorNotice(() => this.retry()));
      } else {
        const history = new InterestHistory(payload.items);
        const period = history.periods()[0];
        if (!period) {
          this.root.append(element("p", "interest-note", "Збережених даних AniList про аніме ще немає."));
        } else {
          this.renderEntries(history, period, payload);
        }
      }
    }

    renderEntries(history, period, payload) {
      const metric = METRICS.anilist_trending;
      const result = new InterestComparison(history, metric.key, period.start, period.end).calculate();
      const serverTime = payload.as_of ? new Date(payload.as_of) : new Date();
      const current = Number.isFinite(serverTime.getTime()) ? serverTime : new Date();
      const today = current.toISOString().slice(0, 10);
      const partial = (Array.isArray(payload.partial_days) ? payload.partial_days : [])
        .some((day) => day >= result.start && day <= result.end);

      let entries = result.growth;
      let description = `${dayLabel(result.start)} → ${dayLabel(result.end)} · пункти активності AniList`;
      if (!result.comparableCount) {
        entries = result.insufficient;
        description = "Порівняння поки недоступне. Показано останні значення активності на AniList.";
      }
      const notes = [description];
      if (result.start === today || result.end === today) notes.push("попередні дані");
      if (partial) notes.push("частковий збір");
      this.root.append(element("p", "interest-note interest-preview-description", notes.join(" · ")));
      if (!entries.length) {
        this.root.append(element("p", "interest-note", "За цей період немає тайтлів зі зростанням."));
        return;
      }
      const list = element("ul", "interest-list interest-preview-list");
      entries.slice(0, PAGE_SIZE).forEach((entry, index) => {
        const row = this.renderEntry(entry, metric);
        if (index >= PREVIEW_MOBILE_SIZE) row.classList.add("home-extra");
        list.append(row);
      });
      this.root.append(list);
    }

    renderEntry(entry, metric) {
      const row = element("li", "interest-row");
      row.dataset.titleId = String(entry.title.id);
      const anchor = internalLink(`${this.pagePath}?title=${encodeURIComponent(entry.title.id)}`, "interest-select");
      anchor.title = entry.title.name;
      const info = element("span", "interest-info");
      const name = element("span", "interest-name", entry.title.name);
      name.lang = "en";
      info.append(name);
      if (entry.comparable) {
        info.append(element("span", "interest-values", `${number(entry.startValue)} → ${number(entry.endValue)}`));
      } else if (entry.latest) {
        info.append(element(
          "span",
          "interest-values",
          `${dayLabel(entry.latest.day)}: ${number(entry.latest.value)} ${metric.unit}`,
        ));
      } else {
        info.append(element("span", "interest-explanation", "Немає даних"));
      }
      const initial = (Array.from(String(entry.title.name || "").trim())[0] || "?").toLocaleUpperCase();
      const thumbnail = poster(entry.title, "", initial);
      thumbnail.setAttribute("aria-hidden", "true");
      anchor.append(thumbnail, info);
      if (entry.comparable) {
        const delta = element("span", "interest-delta");
        delta.append(changeNode(entry.change));
        anchor.append(delta);
      }
      row.append(anchor);
      return row;
    }
  }

  class InterestChart {
    constructor(series, start, end, metric) {
      this.series = series;
      this.start = start;
      this.end = end;
      this.metric = METRICS[metric];
      this.host = element("div", "interest-chart");
      this.observer = null;
      this.width = 0;
      this.hideTimer = 0;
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
      return this.host;
    }

    destroy() {
      if (this.observer) this.observer.disconnect();
      this.observer = null;
      if (this.hideTimer) clearTimeout(this.hideTimer);
      this.hideTimer = 0;
    }

    draw() {
      const width = Math.max(240, Math.floor(this.host.getBoundingClientRect().width || 560));
      this.width = width;
      const days = model.daysBetween(this.start, this.end);
      const values = this.series.flatMap((series) => series.points
        .filter((point) => point.value !== null)
        .map((point) => point.value));
      if (!values.length) {
        this.host.replaceChildren(element("p", "interest-note", "За вибраний період немає збережених значень для графіка."));
        return;
      }

      const missingDays = days.filter((day) => this.series.some((series) => {
        const point = series.points.find((item) => item.day === day);
        return !point || point.value === null;
      }));
      const missingSet = new Set(missingDays);
      const directLabels = missingDays.length > 0 && days.length <= (width < 420 ? 4 : 7);
      const height = width < 420 ? 260 : 300;
      const left = width < 420 ? 48 : 60;
      const right = 24;
      const top = directLabels ? 42 : 20;
      const bottom = 36;
      const plotWidth = width - left - right;
      const plotHeight = height - top - bottom;

      const minimum = Math.min(...values);
      const maximum = Math.max(...values);
      const span = maximum - minimum;
      const padding = span > 0 ? span * 0.12 : Math.max(Math.abs(maximum) * 0.1, 1);
      const rawLow = Math.max(0, minimum - padding);
      const rawHigh = maximum + padding;
      const step = niceStep((rawHigh - rawLow) / 4);
      const low = Math.max(0, Math.floor(rawLow / step) * step);
      const high = Math.ceil(rawHigh / step) * step;

      const x = (day) => days.length === 1
        ? left + plotWidth / 2
        : left + (model.dayDistance(this.start, day) / (days.length - 1)) * plotWidth;
      const y = (value) => top + (1 - (value - low) / (high - low)) * plotHeight;

      const svg = svgElement("svg", {
        viewBox: `0 0 ${width} ${height}`,
        width,
        height,
        role: "group",
        "aria-label": `Графік: ${this.metric.label}, ${rangeLabel(this.start, this.end)}`,
      });
      const bandWidth = days.length > 1 ? plotWidth / (days.length - 1) : plotWidth;
      for (const day of missingDays) {
        const from = Math.max(left - 12, x(day) - bandWidth / 2);
        const to = Math.min(width - 4, x(day) + bandWidth / 2);
        svg.append(svgElement("rect", {
          x: from,
          y: top,
          width: Math.max(1, to - from),
          height: plotHeight,
          class: "interest-gap",
          "data-day": day,
        }));
        if (directLabels) {
          svg.append(svgElement("text", {
            x: x(day), y: 16, "text-anchor": "middle", class: "interest-gap-label",
          }, "Немає"));
          svg.append(svgElement("text", {
            x: x(day), y: 30, "text-anchor": "middle", class: "interest-gap-label",
          }, "даних"));
        }
      }

      const compact = new Intl.NumberFormat("uk-UA", {
        notation: "compact",
        maximumFractionDigits: 1,
      });
      for (let value = low; value <= high + step / 1000; value += step) {
        svg.append(svgElement("line", {
          x1: left, x2: width - right, y1: y(value), y2: y(value), class: "interest-gridline",
        }));
        svg.append(svgElement("text", {
          x: left - 8, y: y(value) + 4, "text-anchor": "end", class: "interest-axis",
        }, Math.abs(high) >= 10000 ? compact.format(value) : number(value)));
      }

      const slots = width < 360 ? 3 : width < 520 ? 4 : 7;
      const indexes = new Set();
      if (days.length <= slots) {
        days.forEach((_, index) => indexes.add(index));
      } else {
        for (let index = 0; index < slots; index += 1) {
          indexes.add(Math.round((index * (days.length - 1)) / (slots - 1)));
        }
      }
      for (const index of indexes) {
        const day = days[index];
        let anchor = "middle";
        if (days.length > 1 && index === 0) anchor = "start";
        if (days.length > 1 && index === days.length - 1) anchor = "end";
        svg.append(svgElement("text", {
          x: x(day), y: height - 12, "text-anchor": anchor, class: "interest-axis",
        }, shortDay(day)));
      }

      const tooltip = element("div", "interest-tooltip");
      tooltip.id = "interest-chart-tooltip";
      tooltip.setAttribute("role", "tooltip");
      tooltip.hidden = true;

      const hide = () => {
        clearTimeout(this.hideTimer);
        this.hideTimer = 0;
        tooltip.hidden = true;
      };
      const scheduleHide = () => {
        clearTimeout(this.hideTimer);
        this.hideTimer = setTimeout(() => {
          const active = document.activeElement;
          if (active && svg.contains(active) && active.classList.contains("interest-point")) return;
          hide();
        }, 150);
      };
      tooltip.addEventListener("mouseenter", () => clearTimeout(this.hideTimer));
      tooltip.addEventListener("mouseleave", scheduleHide);

      const show = (day, pointX, pointY) => {
        clearTimeout(this.hideTimer);
        const lines = [element("strong", "", dayLabel(day, true))];
        for (const series of this.series) {
          const point = series.points.find((item) => item.day === day);
          const value = point && point.value !== null
            ? `${number(point.value)} ${this.metric.unit}`
            : "Немає даних";
          const line = element("div", "", this.series.length > 1 ? `${series.title.name}: ${value}` : value);
          lines.push(line);
        }
        tooltip.replaceChildren(...lines);
        tooltip.hidden = false;
        const tooltipWidth = tooltip.offsetWidth || Math.min(width, 240);
        const tooltipHeight = tooltip.offsetHeight || 60;
        const tooltipLeft = Math.max(0, Math.min(width - tooltipWidth, pointX - tooltipWidth / 2));
        let tooltipTop = pointY - tooltipHeight - 12;
        if (tooltipTop < 0) tooltipTop = pointY + 14;
        tooltip.style.left = `${tooltipLeft}px`;
        tooltip.style.top = `${tooltipTop}px`;
      };

      const bind = (node, day, pointX, pointY, description, focusKey) => {
        node.setAttribute("role", "button");
        node.setAttribute("aria-label", description);
        node.setAttribute("aria-describedby", tooltip.id);
        node.dataset.interestFocus = focusKey;
        node.addEventListener("mouseenter", () => show(day, pointX, pointY));
        node.addEventListener("mouseleave", scheduleHide);
        node.addEventListener("focus", () => show(day, pointX, pointY));
        node.addEventListener("blur", hide);
        node.addEventListener("click", () => show(day, pointX, pointY));
        node.addEventListener("keydown", (event) => {
          if (event.key === "Escape") {
            hide();
          } else if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            show(day, pointX, pointY);
          }
        });
      };

      this.series.forEach((series) => {
        let path = "";
        series.points.forEach((point, index) => {
          if (point.value === null) return;
          const previous = series.points[index - 1];
          const connected = previous && previous.value !== null
            && model.dayDistance(previous.day, point.day) === 1;
          path += `${connected ? "L" : "M"}${x(point.day).toFixed(2)},${y(point.value).toFixed(2)} `;
        });
        const line = svgElement("path", {
          d: path.trim(),
          fill: "none",
          stroke: series.style.color,
          "stroke-width": 2.5,
          "stroke-linecap": "round",
          "stroke-linejoin": "round",
          class: "interest-line",
          "data-title-id": series.title.id,
        });
        if (series.style.dash) line.setAttribute("stroke-dasharray", series.style.dash);
        svg.append(line);
      });

      this.series.forEach((series, seriesIndex) => {
        const controls = [];
        series.points.forEach((point) => {
          const isMissing = point.value === null;
          const px = x(point.day);
          // Missing-day markers sit on the baseline and never represent a stored value.
          const py = isMissing ? top + plotHeight : y(point.value);
          if (isMissing) {
            const firstMissing = this.series.findIndex(
              (item) => item.points.find((entry) => entry.day === point.day)?.value === null,
            );
            if (firstMissing !== seriesIndex) return;
          }

          const group = svgElement("g", {
            class: isMissing ? "interest-point interest-missing-point" : "interest-point",
            "data-day": point.day,
            "data-title-id": series.title.id,
          });
          if (isMissing) {
            group.append(svgElement("circle", { cx: px, cy: py, r: 11, class: "interest-hit" }));
            group.append(svgElement("line", {
              x1: px - 5, x2: px + 5, y1: py, y2: py, class: "interest-missing-mark",
            }));
          } else {
            group.setAttribute("data-value", String(point.value));
            group.append(svgElement("circle", { cx: px, cy: py, r: 13, class: "interest-hit" }));
            const common = {
              fill: series.style.color,
              stroke: "#ffffff",
              "stroke-width": 1.5,
              class: "interest-marker",
            };
            if (series.style.marker === "square") {
              group.append(svgElement("rect", { ...common, x: px - 4.5, y: py - 4.5, width: 9, height: 9 }));
            } else if (series.style.marker === "diamond") {
              group.append(svgElement("path", {
                ...common,
                d: `M${px},${py - 6} L${px + 6},${py} L${px},${py + 6} L${px - 6},${py} Z`,
              }));
            } else {
              group.append(svgElement("circle", { ...common, cx: px, cy: py, r: 5 }));
            }
          }
          const description = isMissing
            ? `${dayLabel(point.day, true)}: Немає даних`
            : `${series.title.name}, ${dayLabel(point.day, true)}: ${number(point.value)} ${this.metric.unit}`;
          bind(group, point.day, px, py, description, `point-${series.title.id}-${point.day}`);
          group.setAttribute("tabindex", controls.length === 0 ? "0" : "-1");
          controls.push(group);
          svg.append(group);
        });
        controls.forEach((control, index) => {
          control.addEventListener("focus", () => {
            controls.forEach((item) => item.setAttribute("tabindex", item === control ? "0" : "-1"));
          });
          control.addEventListener("keydown", (event) => {
            let next = null;
            if (event.key === "ArrowRight" || event.key === "ArrowDown") next = Math.min(controls.length - 1, index + 1);
            if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = Math.max(0, index - 1);
            if (event.key === "Home") next = 0;
            if (event.key === "End") next = controls.length - 1;
            if (next !== null) {
              event.preventDefault();
              controls[next].focus();
            }
          });
        });
      });

      this.host.replaceChildren(svg, tooltip);
    }
  }

  class InterestChangesView {
    constructor({ history, reload, titlePath, initialTitleId = null, now = () => new Date() }) {
      this.reload = reload;
      this.titlePath = titlePath;
      this.now = now;
      this.root = element("section", "card interest-changes");
      this.root.id = "interest-changes";
      this.root.setAttribute("aria-labelledby", "interest-changes-heading");
      this.metric = "anilist_trending";
      this.periodKey = "day";
      this.direction = "growth";
      this.selectedId = initialTitleId;
      this.explicitSelection = initialTitleId !== null;
      this.comparisons = [];
      this.showSingle = false;
      this.chart = null;
      this.destroyed = false;
      this.openSections = { insufficient: false, flagged: false, table: false };
      this.resetLimits();
      this.setHistory(history);
      this.render();
    }

    resetLimits() {
      this.limits = { main: PAGE_SIZE, insufficient: PAGE_SIZE, flagged: PAGE_SIZE };
    }

    setHistory(payload) {
      this.failed = !payload || !Array.isArray(payload.items);
      this.history = new InterestHistory(this.failed ? [] : payload.items);
      this.history.truncated = !this.failed && payload.truncated === true;
      this.partialDays = new Set(!this.failed && Array.isArray(payload.partial_days) ? payload.partial_days : []);
      const serverTime = !this.failed && payload.as_of ? new Date(payload.as_of) : null;
      const current = serverTime && Number.isFinite(serverTime.getTime()) ? serverTime : this.now();
      this.today = current.toISOString().slice(0, 10);
      if (!this.failed) this.recalculate();
    }

    destroy() {
      this.destroyed = true;
      if (this.chart) this.chart.destroy();
      this.chart = null;
    }

    recalculate() {
      const periods = this.history.periods();
      this.period = periods.find((period) => period.key === this.periodKey) || periods[0] || null;
      if (this.period) this.periodKey = this.period.key;
      if (!this.period) {
        this.result = null;
        this.comparison = null;
        this.selectedId = null;
        return;
      }
      this.comparison = new InterestComparison(this.history, this.metric, this.period.start, this.period.end);
      this.result = this.comparison.calculate();
      this.comparisons = this.comparisons.filter((id) => this.history.titles.has(id));
      if (!this.explicitSelection || !this.history.titles.has(this.selectedId)) {
        this.selectedId = this.comparisons.length ? this.comparisons[0] : this.defaultTitle();
        this.explicitSelection = this.comparisons.length > 0;
      }
    }

    defaultTitle() {
      if (!this.result) return null;
      const result = this.result;
      const candidates = [
        ...result[this.direction],
        ...(this.direction === "growth" ? result.flagged : []),
        ...result.comparable,
        ...result.flagged,
        ...result.insufficient,
      ];
      return candidates.length ? candidates[0].title.id : null;
    }

    changeScope(metric, periodKey) {
      this.metric = metric;
      this.periodKey = periodKey;
      this.resetLimits();
      this.recalculate();
      this.render();
    }

    changeDirection(direction) {
      if (this.direction === direction) return;
      this.direction = direction;
      this.limits.main = PAGE_SIZE;
      if (!this.comparisons.length) {
        this.explicitSelection = false;
        this.selectedId = this.defaultTitle();
      }
      this.render();
    }

    selectTitle(id) {
      this.selectedId = id;
      this.explicitSelection = true;
      this.showSingle = this.comparisons.length > 0 && !this.comparisons.includes(id);
      this.render();
      if (typeof window !== "undefined" && window.matchMedia
        && window.matchMedia("(max-width: 900px)").matches) {
        const detail = this.root.querySelector(".interest-detail");
        if (detail) {
          const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
          detail.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
          detail.focus({ preventScroll: true });
        }
      }
    }

    toggleComparison(id, checked) {
      if (checked) {
        if (this.comparisons.length >= MAX_COMPARE || this.comparisons.includes(id)) {
          this.render();
          return;
        }
        this.comparisons.push(id);
        this.selectedId = id;
        this.explicitSelection = true;
        this.showSingle = false;
      } else {
        this.comparisons = this.comparisons.filter((item) => item !== id);
        if (this.comparisons.length && !this.showSingle && !this.comparisons.includes(this.selectedId)) {
          this.selectedId = this.comparisons[this.comparisons.length - 1];
        }
        if (!this.comparisons.length) this.showSingle = false;
      }
      this.render();
    }

    clearComparison() {
      this.comparisons = [];
      this.showSingle = false;
      this.render();
      const target = this.root.querySelector(".interest-detail");
      if (target) target.focus({ preventScroll: true });
    }

    async retry() {
      this.root.querySelector(".interest-error")?.replaceChildren(element("p", "", "Завантаження…"));
      this.root.setAttribute("aria-busy", "true");
      let payload = null;
      try {
        payload = await this.reload();
      } catch (_error) {
        payload = null;
      }
      if (this.destroyed) return;
      this.root.setAttribute("aria-busy", "false");
      this.setHistory(payload);
      this.render();
      const target = this.failed
        ? this.root.querySelector('[data-interest-focus="retry"]')
        : this.root.querySelector("#interest-changes-heading");
      if (target) target.focus({ preventScroll: true });
    }

    render() {
      const active = document.activeElement;
      const focusKey = active && this.root.contains(active) && active.dataset
        ? active.dataset.interestFocus
        : null;
      if (this.chart) this.chart.destroy();
      this.chart = null;

      const heading = element("h1", "", "Зміни інтересу до аніме");
      heading.id = "interest-changes-heading";
      heading.tabIndex = -1;
      this.root.replaceChildren(heading);

      if (this.failed) {
        this.root.append(errorNotice(() => this.retry()));
        return;
      }
      if (!this.result) {
        this.root.append(element("p", "interest-note", "Збережених даних AniList про аніме ще немає."));
        return;
      }

      this.root.append(this.renderSummary(), this.renderControls());
      const layout = element("div", "interest-layout");
      layout.append(this.renderList(), this.renderDetail());
      this.root.append(layout);

      if (this.result.flagged.length) {
        this.root.append(this.renderDisclosure(
          "flagged",
          `Початкове значення популярності — 0 (${number(this.result.flagged.length)})`,
          this.result.flagged,
          "Ці тайтли мають початкову популярність 0, тому показані окремо від основного рейтингу.",
        ));
      }
      if (this.result.insufficient.length && this.result.comparableCount > 0) {
        this.root.append(this.renderDisclosure(
          "insufficient",
          `Без порівняння за цей період (${number(this.result.insufficient.length)})`,
          this.result.insufficient,
          "",
        ));
      }

      if (focusKey) {
        const target = [...this.root.querySelectorAll("[data-interest-focus]")]
          .find((node) => node.dataset.interestFocus === focusKey);
        if (target && !target.disabled) target.focus({ preventScroll: true });
      }
    }

    renderSummary() {
      return summaryNotice(this.result, this.today, this.partialDays);
    }

    controlGroup(label, name, options, current, onChange) {
      const group = element("div", "interest-controls-group");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", label);
      for (const [key, text] of options) {
        const control = button(
          text,
          `interest-button${key === current ? " active" : ""}`,
          () => onChange(key),
          `${name}-${key}`,
        );
        control.setAttribute("aria-pressed", String(key === current));
        group.append(control);
      }
      return group;
    }

    renderControls() {
      const wrap = element("div", "interest-controls");
      wrap.append(
        this.controlGroup(
          "Показник",
          "metric",
          Object.values(METRICS).map((metric) => [metric.key, metric.label]),
          this.metric,
          (key) => {
            if (key !== this.metric) this.changeScope(key, this.periodKey);
          },
        ),
        this.controlGroup(
          "Період",
          "period",
          this.history.periods().map((period) => [period.key, period.label]),
          this.periodKey,
          (key) => {
            if (key !== this.periodKey) this.changeScope(this.metric, key);
          },
        ),
        this.controlGroup(
          "Напрям зміни",
          "direction",
          [["growth", "Зросли"], ["decline", "Знизилися"]],
          this.direction,
          (key) => this.changeDirection(key),
        ),
      );
      const container = element("div");
      container.append(wrap, element("p", "interest-note", METRICS[this.metric].description));
      return container;
    }

    renderList() {
      const result = this.result;
      const panel = element("div", "interest-list-panel");
      const noComparison = result.comparableCount === 0;
      let entries;
      if (noComparison) {
        panel.append(element("h3", "", "Останні збережені значення"));
        let message = "Порівняння за цей період поки недоступне.";
        if (result.startMissing && result.start !== result.end) {
          message = `За ${dayLabel(result.start, true)} немає збережених даних. Порівняння за цей період поки недоступне.`;
        }
        const others = this.history.periods().some((period) => period.key !== this.periodKey
          && period.start < period.end);
        if (others) message += " Оберіть інший доступний період.";
        panel.append(element("p", "interest-note", message));
        entries = result.insufficient;
      } else {
        entries = result[this.direction];
        panel.append(element(
          "h3",
          "",
          this.direction === "growth" ? "Найбільше зростання" : "Найбільше зниження",
        ));
        if (!entries.length) {
          panel.append(element(
            "p",
            "interest-note",
            this.direction === "growth"
              ? "За цей період немає тайтлів зі зростанням."
              : "За цей період немає тайтлів зі зниженням.",
          ));
        }
      }

      const limit = this.comparisons.length >= MAX_COMPARE;
      panel.append(element(
        "p",
        "interest-note interest-compare-hint",
        limit
          ? "Обрано три тайтли. Щоб додати інший, зніміть позначку з одного з них."
          : `Позначте до трьох тайтлів, щоб порівняти їх на одному графіку. Обрано: ${this.comparisons.length}.`,
      ));
      panel.append(...this.paginatedList("main", entries, entries));
      if (!noComparison && result.unchanged.length) {
        panel.append(element(
          "p",
          "interest-note",
          `Без змін за цей період: ${number(result.unchanged.length)}.`,
        ));
      }
      return panel;
    }

    paginatedList(key, entries, scaleEntries) {
      const list = element("ul", "interest-list");
      const maximum = scaleEntries.reduce(
        (max, entry) => Math.max(max, entry.change === null ? 0 : Math.abs(entry.change)),
        0,
      );
      const visible = entries.slice(0, this.limits[key]);
      for (const entry of visible) list.append(this.renderRow(entry, key, maximum));
      const nodes = [list];
      if (visible.length < entries.length) {
        nodes.push(button("Показати ще", "interest-button interest-more", () => {
          const firstNew = entries[this.limits[key]];
          this.limits[key] += PAGE_SIZE;
          this.render();
          if (firstNew) {
            const target = [...this.root.querySelectorAll("[data-interest-focus]")]
              .find((node) => node.dataset.interestFocus === `${key}-select-${firstNew.title.id}`);
            if (target) target.focus({ preventScroll: true });
          }
        }, `${key}-more`));
      }
      return nodes;
    }

    renderRow(entry, group, maximum) {
      const title = entry.title;
      const row = element("li", "interest-row");
      row.dataset.titleId = String(title.id);
      if (this.selectedId === title.id) row.classList.add("selected");

      const select = button("", "interest-select", () => this.selectTitle(title.id), `${group}-select-${title.id}`);
      select.title = title.name;
      select.setAttribute("aria-pressed", String(this.selectedId === title.id));
      select.append(poster(title));

      const info = element("span", "interest-info");
      const name = element("span", "interest-name", title.name);
      name.lang = "en";
      info.append(name);
      const metric = METRICS[entry.metric];

      if (entry.comparable) {
        info.append(element("span", "interest-values", `${number(entry.startValue)} → ${number(entry.endValue)}`));
        const bar = element("span", "interest-bar");
        bar.setAttribute("aria-hidden", "true");
        const fill = element("span", `interest-bar-fill ${tone(entry.change)}`.trim());
        fill.style.width = `${maximum > 0 ? (Math.abs(entry.change) / maximum) * 100 : 0}%`;
        bar.append(fill);
        info.append(bar);
        if (entry.flagged) {
          info.append(element("span", "interest-flag", "Початкове значення популярності — 0"));
        }
      } else if (entry.stored.length === 1) {
        const point = entry.stored[0];
        info.append(
          element("span", "interest-values", `${number(point.value)} ${metric.unit}`),
          element(
            "span",
            "interest-explanation",
            `Перший збережений день: ${dayLabel(point.day)}. Для порівняння потрібен ще один день.`,
          ),
        );
      } else if (entry.available.length) {
        const points = this.summaryPoints(entry.available);
        info.append(
          element(
            "span",
            "interest-explanation",
            points.map((point) => `${dayLabel(point.day, this.crossesYears())}: ${number(point.value)}`).join(" · "),
          ),
          element("span", "interest-explanation", this.missingExplanation(entry)),
        );
      } else {
        info.append(element("span", "interest-explanation", "Немає збережених даних цього показника."));
      }
      select.append(info);

      if (entry.comparable) {
        const change = element("span", "interest-delta");
        change.append(changeNode(entry.change), element("span", "interest-unit", metric.unit));
        select.append(change);
      }
      row.append(select);

      const label = element("label", "interest-compare");
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.checked = this.comparisons.includes(title.id);
      checkbox.disabled = !checkbox.checked && this.comparisons.length >= MAX_COMPARE;
      checkbox.dataset.interestFocus = `${group}-compare-${title.id}`;
      checkbox.setAttribute("aria-label", `Порівняти: ${title.name}`);
      checkbox.addEventListener("change", () => this.toggleComparison(title.id, checkbox.checked));
      label.append(checkbox, element("span", "", "Порівняти"));
      row.append(label);
      return row;
    }

    crossesYears() {
      return Boolean(this.history.firstDay && this.history.lastDay
        && this.history.firstDay.slice(0, 4) !== this.history.lastDay.slice(0, 4));
    }

    summaryPoints(points) {
      if (points.length <= 4) return points;
      return [points[0], ...points.slice(-3)];
    }

    missingExplanation(entry) {
      if (entry.start === entry.end) return "Для порівняння потрібен ще один день.";
      const missing = [];
      if (entry.startValue === null) missing.push(dayLabel(entry.start, this.crossesYears()));
      if (entry.endValue === null) missing.push(dayLabel(entry.end, this.crossesYears()));
      return `Немає даних: ${missing.join(", ")}.`;
    }

    renderDisclosure(key, title, entries, description) {
      const details = element("details", "interest-disclosure");
      details.open = this.openSections[key];
      const summary = element("summary", "", title);
      summary.dataset.interestFocus = `${key}-summary`;
      details.append(summary);
      const content = element("div", "interest-disclosure-content");
      details.append(content);
      const fill = () => {
        if (content.childElementCount) return;
        if (description) content.append(element("p", "interest-note", description));
        content.append(...this.paginatedList(key, entries, entries));
      };
      if (details.open) fill();
      details.addEventListener("toggle", () => {
        if (!details.isConnected) return;
        this.openSections[key] = details.open;
        if (details.open) fill();
      });
      return details;
    }

    renderDetail() {
      const panel = element("aside", "interest-detail");
      panel.tabIndex = -1;
      panel.setAttribute("aria-label", "Збережена історія вибраного тайтла");
      if (this.selectedId === null) {
        panel.append(element("p", "interest-note", "Оберіть тайтл, щоб побачити його збережену історію."));
        return panel;
      }

      const entry = this.comparison.entry(this.selectedId);
      const comparing = this.comparisons.length > 0 && !this.showSingle;
      const chartIds = comparing ? this.comparisons : [this.selectedId];

      const header = element("div", "interest-detail-header");
      header.append(poster(entry.title, "interest-poster-large"));
      const heading = element("div", "interest-detail-heading");
      const name = element("h3", "", entry.title.name);
      name.lang = "en";
      heading.append(name);
      const anchor = element("a", "interest-title-link", "Відкрити сторінку тайтла");
      anchor.href = this.titlePath(entry.title.id);
      anchor.dataset.link = "";
      heading.append(anchor);
      header.append(heading);
      panel.append(header);

      panel.append(this.renderMetricDetail(entry, true));

      let start = this.result.start;
      let end = this.result.end;
      const hasPoints = chartIds.some((id) => [...this.history.series(id, this.metric).keys()]
        .some((day) => day >= start && day <= end));
      if (!hasPoints && !comparing && entry.latest) {
        start = entry.latest.day;
        end = entry.latest.day;
        panel.append(element(
          "p",
          "interest-note",
          `За вибраний період даних немає. Показано останнє збережене значення за ${dayLabel(start, true)}.`,
        ));
      }

      const series = chartIds.map((id, index) => ({
        title: this.history.titles.get(id),
        points: this.history.points(id, this.metric, start, end),
        style: SERIES_STYLES[index],
      }));

      if (this.comparisons.length) {
        const toolbar = element("div", "interest-comparison-toolbar");
        if (this.showSingle) {
          toolbar.append(button("Повернутися до порівняння", "interest-button", () => {
            this.showSingle = false;
            this.selectedId = this.comparisons[0];
            this.render();
          }, "return-comparison"));
        }
        toolbar.append(button("Очистити порівняння", "interest-button", () => this.clearComparison(), "clear-comparison"));
        panel.append(toolbar);
      }

      if (comparing) panel.append(this.renderLegend(series));

      this.chart = new InterestChart(series, start, end, this.metric);
      panel.append(this.chart.mount());

      const missing = element("div", "interest-missing-list");
      for (const item of series) {
        const days = item.points.filter((point) => point.value === null).map((point) => point.day);
        if (!days.length) continue;
        const prefix = series.length > 1 ? `${item.title.name} — немає даних` : "Немає даних";
        missing.append(element("p", "interest-note", `${prefix}: ${groupedDays(days)}.`));
      }
      if (missing.childElementCount) panel.append(missing);

      panel.append(this.renderTable(series, start, end));

      const otherMetric = this.metric === "anilist_trending" ? "anilist_popularity" : "anilist_trending";
      const other = new InterestComparison(
        this.history,
        otherMetric,
        this.result.start,
        this.result.end,
      ).entry(this.selectedId);
      const otherBox = element("div", "interest-other");
      otherBox.append(this.renderMetricDetail(other, false));
      panel.append(otherBox);
      return panel;
    }

    renderMetricDetail(entry, primary) {
      const metric = METRICS[entry.metric];
      const box = element("div", primary ? "interest-metric interest-metric-primary" : "interest-metric");
      box.append(element("div", "interest-metric-label", metric.label));
      if (entry.comparable) {
        const line = element("div", "interest-metric-line");
        line.append(
          element("span", "", `${number(entry.startValue)} → ${number(entry.endValue)}`),
          changeNode(entry.change, "interest-detail-change"),
          element("span", "interest-unit", metric.unit),
        );
        box.append(line, element("p", "interest-note", percentageText(entry)));
        if (entry.flagged) {
          box.append(element("p", "interest-flag", "Початкове значення популярності — 0"));
        }
      } else if (entry.latest) {
        box.append(element(
          "p",
          "",
          `${dayLabel(entry.latest.day, true)}: ${number(entry.latest.value)} ${metric.unit}`,
        ));
        const text = entry.stored.length === 1
          ? `Перший збережений день: ${dayLabel(entry.stored[0].day)}. Для порівняння потрібен ще один день.`
          : `Порівняння за цей період недоступне. ${this.missingExplanation(entry)}`;
        box.append(element("p", "interest-note", text));
      } else {
        box.append(element("p", "interest-note", "Немає даних"));
      }
      return box;
    }

    renderLegend(series) {
      const legend = element("ul", "interest-legend");
      legend.setAttribute("aria-label", "Тайтли на графіку");
      for (const item of series) {
        const li = element("li");
        const swatch = svgElement("svg", { width: 32, height: 12, viewBox: "0 0 32 12", "aria-hidden": "true" });
        const line = svgElement("line", {
          x1: 1, x2: 31, y1: 6, y2: 6, stroke: item.style.color, "stroke-width": 2.5,
          "stroke-linecap": "round",
        });
        if (item.style.dash) line.setAttribute("stroke-dasharray", item.style.dash);
        swatch.append(line);
        const entry = this.comparison.entry(item.title.id);
        const control = button("", "interest-legend-button", () => {
          this.selectedId = item.title.id;
          this.explicitSelection = true;
          this.render();
        }, `legend-${item.title.id}`);
        control.setAttribute("aria-pressed", String(this.selectedId === item.title.id));
        const name = element("span", "interest-legend-name", item.title.name);
        name.lang = "en";
        control.append(swatch, name);
        if (entry.comparable) {
          control.append(changeNode(entry.change, "interest-legend-change"));
        } else {
          control.append(element("span", "interest-note", "Без порівняння"));
        }
        li.append(control);
        legend.append(li);
      }
      return legend;
    }

    renderTable(series, start, end) {
      const details = element("details", "interest-data");
      details.open = this.openSections.table;
      const summary = element("summary", "", "Значення за днями");
      summary.dataset.interestFocus = "table-summary";
      details.append(summary);
      const fill = () => {
        if (details.childElementCount > 1) return;
        const wrap = element("div", "interest-table-wrap");
        wrap.tabIndex = 0;
        wrap.setAttribute("role", "region");
        wrap.setAttribute("aria-label", "Значення за днями");
        const table = element("table", "interest-table");
        table.append(element("caption", "interest-sr-only", `${METRICS[this.metric].label}: ${METRICS[this.metric].unit}`));
        const head = element("thead");
        const headRow = element("tr");
        for (const text of ["День (UTC)", ...series.map((item) => item.title.name)]) {
          const th = element("th", "", text);
          th.scope = "col";
          headRow.append(th);
        }
        head.append(headRow);
        const body = element("tbody");
        model.daysBetween(start, end).forEach((day, index) => {
          const row = element("tr");
          const th = element("th", "", dayLabel(day, true));
          th.scope = "row";
          row.append(th);
          for (const item of series) {
            row.append(element("td", "", number(item.points[index].value)));
          }
          body.append(row);
        });
        table.append(head, body);
        wrap.append(table);
        details.append(wrap);
      };
      if (details.open) fill();
      details.addEventListener("toggle", () => {
        if (!details.isConnected) return;
        this.openSections.table = details.open;
        if (details.open) fill();
      });
      return details;
    }
  }

  const api = { InterestChangesView, InterestChangesPreview, InterestChart };
  root.MvsInterest = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

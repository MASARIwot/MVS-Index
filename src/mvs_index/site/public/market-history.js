/* Stored market sessions shared by the index and company pages. */
(function (root) {
  const MONTHS = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
  ];
  const RANGES = [
    { id: "1m", label: "1 місяць", months: 1 },
    { id: "3m", label: "3 місяці", months: 3 },
    { id: "1y", label: "1 рік", months: 12 },
    { id: "all", label: "Уся історія", months: 0 },
  ];

  function missing(value) {
    return value === null || value === undefined || value === "" || !Number.isFinite(Number(value));
  }

  function element(tag, className = "", text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function sessionTime(day) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(day || ""));
    if (!match) return NaN;
    const time = Date.parse(`${day}T00:00:00Z`);
    if (!Number.isFinite(time) || new Date(time).toISOString().slice(0, 10) !== day) return NaN;
    return time / 1000;
  }

  function date(day) {
    if (!day) return "немає";
    if (!Number.isFinite(sessionTime(day))) return String(day);
    const [year, month, dayOfMonth] = day.split("-").map(Number);
    return `${dayOfMonth} ${MONTHS[month - 1]} ${year}`;
  }

  function number(value, digits = 2) {
    if (missing(value)) return "немає";
    const n = Number(value);
    const maximum = n !== 0 && Math.abs(n) < 1 ? Math.max(digits, 4) : digits;
    return n.toLocaleString("uk-UA", {
      minimumFractionDigits: digits,
      maximumFractionDigits: maximum,
    });
  }

  function plainNumber(value) {
    if (missing(value)) return "немає";
    return Number(value).toLocaleString("uk-UA", { maximumFractionDigits: 4 });
  }

  function money(value, currency) {
    if (missing(value)) return "немає";
    return `${number(value)} ${currency || ""}`.trim();
  }

  function percent(value) {
    if (missing(value)) return "немає";
    const p = Number(value) * 100;
    const rounded = Math.round(Math.abs(p) * 100) / 100;
    const sign = rounded === 0 ? "" : p > 0 ? "+" : "-";
    return `${sign}${number(rounded)}%`;
  }

  function tone(value) {
    if (missing(value)) return "";
    const p = Number(value) * 100;
    if (Math.round(Math.abs(p) * 100) === 0) return "";
    return p > 0 ? "up" : "down";
  }

  function staleLabel(item) {
    return item && item.stale ? "Застарілі дані" : "Без позначки застарілості";
  }

  function storedSessions(items) {
    return (items || [])
      .filter((item) => item && Number.isFinite(sessionTime(item.session_date)))
      .slice()
      .sort((a, b) => sessionTime(a.session_date) - sessionTime(b.session_date));
  }

  function subtractMonths(day, months) {
    const [year, month, dayOfMonth] = day.split("-").map(Number);
    const result = new Date(Date.UTC(year, month - 1 - months, 1));
    const lastDay = new Date(
      Date.UTC(result.getUTCFullYear(), result.getUTCMonth() + 1, 0),
    ).getUTCDate();
    result.setUTCDate(Math.min(dayOfMonth, lastDay));
    return result.toISOString().slice(0, 10);
  }

  function filterSessions(items, rangeId) {
    const range = RANGES.find((entry) => entry.id === rangeId);
    if (!range || !range.months || !items.length) return items.slice();
    const end = items[items.length - 1].session_date;
    const start = subtractMonths(end, range.months);
    return items.filter((item) => item.session_date >= start && item.session_date <= end);
  }

  function nearestSession(items, time) {
    if (!items.length) return -1;
    let low = 0;
    let high = items.length - 1;
    while (low < high) {
      const middle = Math.floor((low + high) / 2);
      if (sessionTime(items[middle].session_date) < time) low = middle + 1;
      else high = middle;
    }
    if (
      low > 0 &&
      time - sessionTime(items[low - 1].session_date) <= sessionTime(items[low].session_date) - time
    ) {
      return low - 1;
    }
    return low;
  }

  /* columns: [{ label, numeric, extra, render(row) -> Node | string }] */
  function table(captionText, columns, rows, { className = "", onRowClick = null } = {}) {
    const wrap = element("div", `market-table-wrap ${className}`.trim());
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", captionText);
    const tbl = element("table", "market-table");
    tbl.setAttribute("role", "table");
    const caption = element("caption", "", captionText);
    tbl.append(caption);
    const head = element("thead");
    head.setAttribute("role", "rowgroup");
    const headerRow = element("tr");
    headerRow.setAttribute("role", "row");
    for (const column of columns) {
      const th = element(
        "th",
        [column.numeric ? "numeric" : "", column.extra ? "market-extra" : ""].filter(Boolean).join(" "),
        column.label,
      );
      th.scope = "col";
      th.setAttribute("role", "columnheader");
      headerRow.append(th);
    }
    head.append(headerRow);
    const body = element("tbody");
    body.setAttribute("role", "rowgroup");
    const fragment = document.createDocumentFragment();
    for (const item of rows) {
      const tr = element("tr", onRowClick ? "market-link-row" : "");
      tr.setAttribute("role", "row");
      columns.forEach((column, index) => {
        const cell = element(
          index === 0 ? "th" : "td",
          [
            column.numeric ? "numeric" : "",
            column.extra ? "market-extra" : "",
            column.className || "",
            column.tone ? column.tone(item) : "",
          ].filter(Boolean).join(" "),
        );
        if (index === 0) cell.scope = "row";
        cell.setAttribute("role", index === 0 ? "rowheader" : "cell");
        const label = element("span", "market-cell-label", column.label);
        label.setAttribute("aria-hidden", "true");
        const content = element("span", "market-cell-content");
        const value = column.render(item);
        if (value instanceof Node) content.append(value);
        else content.textContent = value;
        cell.append(label, content);
        tr.append(cell);
      });
      if (onRowClick) tr.addEventListener("click", (event) => onRowClick(event, tr, item));
      fragment.append(tr);
    }
    body.append(fragment);
    tbl.append(head, body);
    wrap.append(tbl);
    return wrap;
  }

  class MarketHistoryView {
    constructor(options) {
      this.options = options;
      this.items = storedSessions(options.items);
      this.range = "all";
      this.mode = "chart";
      this.visible = this.items.slice();
      this.selected = this.visible.length - 1;
      this.plot = null;
      this.root = element("section", "market-history");
      this.root.setAttribute("aria-label", options.title);
      this.build();
    }

    build() {
      const { id, title, valueLabel, currency, emptyText } = this.options;
      const heading = element("div", "market-history-heading");
      heading.append(element("h2", "", title));

      const controls = element("div", "market-controls");
      this.rangeButtons = this.buttonGroup(
        "Період",
        RANGES,
        (range) => {
          this.range = range;
          this.updateRange();
        },
      );
      this.modeButtons = this.buttonGroup(
        "Вигляд",
        [
          { id: "chart", label: "Графік" },
          { id: "table", label: "Таблиця" },
        ],
        (mode) => {
          this.mode = mode;
          this.render();
        },
      );
      controls.append(this.rangeButtons.group, this.modeButtons.group);

      this.readout = element("dl", "market-readout");
      this.readout.id = `${id}-readout`;
      this.readoutDate = element("dd");
      this.readoutValue = element("dd", "market-readout-value");
      this.readoutStatus = element("dd");
      for (const [label, value] of [
        ["Обрана сесія", this.readoutDate],
        [valueLabel, this.readoutValue],
        ["Стан даних", this.readoutStatus],
      ]) {
        const group = element("div");
        group.append(element("dt", "", label), value);
        this.readout.append(group);
      }

      this.chartPanel = element("div", "market-chart-panel");
      this.axisLabel = element(
        "div",
        "market-axis-label",
        `${valueLabel}${currency ? `, ${currency}` : ""}`,
      );
      this.host = element("div", "chart market-chart");
      this.host.id = id;
      this.host.tabIndex = 0;
      this.host.setAttribute("role", "slider");
      this.host.setAttribute("aria-label", `${title}. Вибір збереженої сесії`);
      this.host.setAttribute("aria-orientation", "horizontal");
      const hint = element(
        "p",
        "market-chart-hint",
        "Наведіть курсор або торкніться графіка, щоб обрати збережену сесію. З клавіатури використовуйте стрілки, Home і End.",
      );
      hint.id = `${id}-hint`;
      this.host.setAttribute("aria-describedby", hint.id);

      const legend = element("ul", "market-legend");
      legend.setAttribute("aria-label", "Позначення на графіку");
      for (const [kind, text] of [
        ["line", `${valueLabel}${currency ? `, ${currency}` : ""}`],
        ["selected", "Обрана сесія"],
        ["stale", "Застарілі дані"],
      ]) {
        const li = element("li");
        const swatch = element("span", `market-swatch market-swatch-${kind}`);
        swatch.setAttribute("aria-hidden", "true");
        li.append(swatch, document.createTextNode(text));
        legend.append(li);
      }
      const axis = element("div", "market-x-axis", "Дата сесії");
      this.chartPanel.append(this.axisLabel, this.host, axis, legend, hint);

      this.tablePanel = element("div", "market-history-table");
      this.summary = element("p", "market-history-summary");
      this.empty = element("p", "empty-line", emptyText);

      this.root.append(heading, controls, this.readout, this.chartPanel, this.tablePanel, this.empty, this.summary);
      this.controls = controls;
      this.bindChart();
    }

    buttonGroup(label, entries, onChange) {
      const group = element("div", "market-control-group");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", label);
      group.append(element("span", "market-control-label", label));
      const buttons = element("div", "market-buttons");
      const byId = new Map();
      for (const entry of entries) {
        const button = element("button", "", entry.label);
        button.type = "button";
        button.addEventListener("click", () => onChange(entry.id));
        byId.set(entry.id, button);
        buttons.append(button);
      }
      group.append(buttons);
      return { group, byId };
    }

    bindChart() {
      const selectPointer = (event) => {
        const u = this.plot;
        if (!u || !this.visible.length) return;
        const canvas = u.ctx.canvas;
        const rect = canvas.getBoundingClientRect();
        if (!rect.width || !u.bbox.width) return;
        const scale = canvas.width / rect.width;
        const left = rect.left + u.bbox.left / scale;
        const width = u.bbox.width / scale;
        const fraction = Math.max(0, Math.min(1, (event.clientX - left) / width));
        const time = u.scales.x.min + fraction * (u.scales.x.max - u.scales.x.min);
        this.select(nearestSession(this.visible, time));
      };
      this.host.addEventListener("pointermove", (event) => {
        if (event.pointerType === "mouse" || event.pointerType === "pen") selectPointer(event);
      });
      this.host.addEventListener("click", selectPointer);
      this.host.addEventListener("keydown", (event) => {
        if (!this.visible.length || event.altKey || event.ctrlKey || event.metaKey) return;
        let next;
        switch (event.key) {
          case "ArrowLeft":
          case "ArrowDown":
            next = this.selected - 1;
            break;
          case "ArrowRight":
          case "ArrowUp":
            next = this.selected + 1;
            break;
          case "PageDown":
            next = this.selected - 10;
            break;
          case "PageUp":
            next = this.selected + 10;
            break;
          case "Home":
            next = 0;
            break;
          case "End":
            next = this.visible.length - 1;
            break;
          default:
            return;
        }
        event.preventDefault();
        this.select(Math.max(0, Math.min(this.visible.length - 1, next)));
      });
    }

    updateRange() {
      const previous = this.visible[this.selected];
      this.visible = filterSessions(this.items, this.range);
      const retained = previous ? this.visible.indexOf(previous) : -1;
      this.selected = retained >= 0 ? retained : this.visible.length - 1;
      this.render();
    }

    render() {
      for (const [id, button] of this.rangeButtons.byId) {
        button.setAttribute("aria-pressed", String(id === this.range));
      }
      for (const [id, button] of this.modeButtons.byId) {
        button.setAttribute("aria-pressed", String(id === this.mode));
      }
      const hasData = this.visible.length > 0;
      this.controls.hidden = this.items.length === 0;
      this.readout.hidden = !hasData;
      this.chartPanel.hidden = !hasData || this.mode !== "chart";
      this.tablePanel.hidden = !hasData || this.mode !== "table";
      this.empty.hidden = hasData;
      this.tablePanel.replaceChildren();

      if (!hasData) {
        this.options.clear();
        this.plot = null;
        this.summary.textContent = "";
        return;
      }

      const first = this.visible[0];
      const last = this.visible[this.visible.length - 1];
      this.summary.textContent =
        `${date(first.session_date)} — ${date(last.session_date)}. ` +
        `Збережених сесій: ${this.visible.length.toLocaleString("uk-UA")}. ` +
        "Дні без збережених даних не додаються.";
      this.updateReadout();

      if (this.mode === "chart") {
        this.draw();
      } else {
        this.options.clear();
        this.plot = null;
        const { valueLabel, currency } = this.options;
        this.tablePanel.append(
          table(
            "Збережені сесії, від найновішої до найстарішої",
            [
              { label: "Сесія", render: (item) => date(item.session_date) },
              {
                label: `${valueLabel}${currency ? `, ${currency}` : ""}`,
                numeric: true,
                render: (item) => number(item[this.options.valueKey]),
              },
              {
                label: "Стан даних",
                render: (item) => staleLabel(item),
                tone: (item) => (item.stale ? "market-stale-text" : ""),
              },
            ],
            this.visible.slice().reverse(),
            { className: "market-sessions-table" },
          ),
        );
      }
    }

    draw() {
      if (this.mode !== "chart" || !this.visible.length) return;
      this.plot = this.options.draw(this.host, this.visible, this.options.valueKey, this) || null;
    }

    select(index) {
      if (index < 0 || index >= this.visible.length || index === this.selected) return;
      this.selected = index;
      this.updateReadout();
      if (this.plot) this.plot.redraw(false, false);
    }

    updateReadout() {
      const item = this.visible[this.selected];
      if (!item) return;
      const value = money(item[this.options.valueKey], this.options.currency);
      const status = staleLabel(item);
      this.readoutDate.textContent = date(item.session_date);
      this.readoutValue.textContent = value;
      this.readoutStatus.textContent = status;
      this.readoutStatus.className = item.stale ? "market-stale-text" : "";
      this.host.setAttribute("aria-valuemin", "1");
      this.host.setAttribute("aria-valuemax", String(this.visible.length));
      this.host.setAttribute("aria-valuenow", String(this.selected + 1));
      this.host.setAttribute(
        "aria-valuetext",
        `${date(item.session_date)}, ${value}, ${status.toLowerCase()}`,
      );
    }

    paintSelection(u) {
      const ctx = u.ctx;
      const rect = ctx.canvas.getBoundingClientRect();
      const scale = rect.width ? ctx.canvas.width / rect.width : 1;
      const key = this.options.valueKey;
      const point = (item) => {
        if (!item || missing(item[key])) return null;
        return [
          u.valToPos(sessionTime(item.session_date), "x", true),
          u.valToPos(Number(item[key]), "y", true),
        ];
      };
      const circle = (position, radius, fill, stroke) => {
        ctx.beginPath();
        ctx.arc(position[0], position[1], radius * scale, 0, Math.PI * 2);
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.lineWidth = 2 * scale;
        ctx.strokeStyle = stroke;
        ctx.stroke();
      };

      ctx.save();
      for (const item of this.visible) {
        if (!item.stale) continue;
        const position = point(item);
        if (position) circle(position, 2.5, "#b7791f", "#b7791f");
      }
      const selected = point(this.visible[this.selected]);
      if (selected) {
        ctx.beginPath();
        ctx.setLineDash([4 * scale, 4 * scale]);
        ctx.lineWidth = scale;
        ctx.strokeStyle = "rgba(34, 34, 98, 0.55)";
        ctx.moveTo(selected[0], u.bbox.top);
        ctx.lineTo(selected[0], u.bbox.top + u.bbox.height);
        ctx.stroke();
        ctx.setLineDash([]);
        const stale = this.visible[this.selected].stale;
        circle(selected, 5.5, stale ? "#b7791f" : "#ffffff", "#222262");
      }
      ctx.restore();
    }
  }

  const api = {
    MarketHistoryView,
    missing,
    element,
    sessionTime,
    date,
    number,
    plainNumber,
    money,
    percent,
    tone,
    staleLabel,
    storedSessions,
    filterSessions,
    nearestSession,
    table,
  };
  root.MvsMarketHistory = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

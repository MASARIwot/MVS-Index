/* Upcoming episodes from the stored AniList schedule. */
(function (root) {
  const TIMEZONE = "Europe/Oslo";
  const REFRESH_MS = 5 * 60 * 1000;
  const dayFormat = new Intl.DateTimeFormat("en-CA", {
    timeZone: TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const clockFormat = new Intl.DateTimeFormat("uk-UA", {
    timeZone: TIMEZONE,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const secondsFormat = new Intl.DateTimeFormat("uk-UA", {
    timeZone: TIMEZONE,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });

  function parseInstant(value) {
    if (typeof value !== "string" || !/(Z|[+-]\d{2}:\d{2})$/i.test(value)) {
      return NaN;
    }
    return Date.parse(value);
  }

  function dayKey(value) {
    const parts = Object.fromEntries(
      dayFormat.formatToParts(new Date(value)).map((part) => [part.type, part.value]),
    );
    return `${parts.year}-${parts.month}-${parts.day}`;
  }

  function formatClock(value) {
    const date = new Date(value);
    return (date.getUTCSeconds() === 0 ? clockFormat : secondsFormat).format(date);
  }

  function countdown(value, now) {
    const instant = parseInstant(value);
    if (!Number.isFinite(instant)) {
      return "";
    }
    const remaining = instant - now;
    if (remaining <= 0) {
      return "Запланований час настав";
    }
    const seconds = Math.ceil(remaining / 1000);
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const rest = seconds % 60;
    if (days > 0) {
      return `через ${days} дн. ${hours} год.`;
    }
    if (hours > 0) {
      return `через ${hours} год. ${minutes} хв.`;
    }
    if (minutes > 0) {
      return `через ${minutes} хв. ${rest} с`;
    }
    return `через ${rest} с`;
  }

  function episodeCount(count) {
    const last = count % 10;
    const lastTwo = count % 100;
    if (last === 1 && lastTwo !== 11) {
      return `${count} епізод`;
    }
    if (last >= 2 && last <= 4 && (lastTwo < 12 || lastTwo > 14)) {
      return `${count} епізоди`;
    }
    return `${count} епізодів`;
  }

  function storedEpisodes(items) {
    return (Array.isArray(items) ? items : [])
      .filter(
        (item) =>
          item &&
          Number.isFinite(parseInstant(item.airing_at)) &&
          Number.isInteger(item.episode) &&
          item.episode >= 0 &&
          String(item.title_uk || item.title_en || "").trim(),
      )
      .slice()
      .sort(
        (a, b) =>
          parseInstant(a.airing_at) - parseInstant(b.airing_at) ||
          a.media_id - b.media_id ||
          a.episode - b.episode ||
          a.anilist_id - b.anilist_id,
      );
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  }

  class EpisodeSchedulePage {
    constructor(ui) {
      this.ui = ui;
      this.timer = 0;
      this.generation = 0;
    }

    stop() {
      this.generation += 1;
      window.clearInterval(this.timer);
      this.timer = 0;
    }

    navigation(current) {
      const nav = element("nav", "calendar-sections");
      nav.setAttribute("aria-label", "Розділи календаря");
      for (const [key, path, label] of [
        ["calendar", "/calendar", "Прем’єри та фінали"],
        ["episodes", "/calendar/episodes", "Розклад епізодів"],
      ]) {
        const anchor = this.ui.link(path, label);
        if (key === current) {
          anchor.setAttribute("aria-current", "page");
        }
        nav.append(anchor);
      }
      return nav;
    }

    async fetchSchedule() {
      const response = await fetch("/api/v1/episodes", { cache: "no-store" });
      if (!response.ok) {
        throw new Error("unavailable");
      }
      const payload = await response.json();
      if (!payload || !Array.isArray(payload.items)) {
        throw new Error("unavailable");
      }
      return payload;
    }

    async render(view) {
      this.stop();
      const generation = this.generation;
      const [status, initial] = await Promise.all([
        this.ui.readStatus().catch(() => null),
        this.fetchSchedule().catch(() => null),
      ]);
      if (generation !== this.generation) {
        return;
      }
      this.ui.setUpdated(status);

      const section = element("section", "card episode-schedule");
      const header = element("div", "episode-schedule-header");
      header.append(element("h1", "", "Розклад епізодів"));
      header.append(
        element(
          "p",
          "episode-schedule-intro",
          "Найближчі сім днів. Основне джерело часу виходу епізодів — AniList; інші джерела вказано біля епізодів. Часовий пояс Осло (Europe/Oslo).",
        ),
      );
      const updated = element("p", "episode-schedule-updated");
      header.append(updated);
      const filters = element("div", "episode-day-filters");
      filters.setAttribute("role", "group");
      filters.setAttribute("aria-label", "День виходу епізодів");
      const notice = element("div", "episode-schedule-notice");
      notice.setAttribute("role", "status");
      const content = element("div", "episode-schedule-content");
      section.append(this.navigation("episodes"), header, filters, notice, content);
      view.append(section);

      let payload = initial;
      let offset = 0;
      let selected = new URLSearchParams(location.search).get("day") || "all";
      let renderedDay = "";
      let lastFetch = Date.now();
      let loading = false;
      let readFailed = initial === null;
      let countdowns = [];
      const now = () => Date.now() + offset;
      const week = this.ui.week;

      const setOffset = () => {
        const server = payload ? parseInstant(payload.as_of) : NaN;
        offset = Number.isFinite(server) ? server - Date.now() : 0;
      };
      setOffset();

      const button = (label, className, action) => {
        const node = element("button", className, label);
        node.type = "button";
        node.addEventListener("click", action);
        return node;
      };

      const renderEpisode = (item) => {
        const row = element("li", "episode-airing");
        const time = element("time", "episode-airing-time", formatClock(parseInstant(item.airing_at)));
        time.dateTime = item.airing_at;

        const body = element("div", "episode-airing-body");
        const title = String(item.title_uk || item.title_en || "").trim();
        const heading = element("h3", "episode-airing-title");
        const titleId = this.ui.titleId(item.title_id);
        if (titleId) {
          heading.append(this.ui.link(this.ui.titlePath(titleId), title));
        } else {
          heading.textContent = title;
        }
        body.append(heading, element("p", "episode-airing-number", `Епізод ${item.episode}`));
        if (item.source && item.source !== "anilist" && window.MvsSupplemental) {
          if (item.channel) {
            body.append(element("p", "episode-airing-channel", item.channel));
          }
          body.append(window.MvsSupplemental.credit(item));
        }

        const counter = element("span", "episode-countdown", countdown(item.airing_at, now()));
        body.append(counter);
        countdowns.push({ item, row, counter });
        row.append(time, this.ui.poster(item), body);
        return row;
      };

      const paint = () => {
        const current = now();
        const today = dayKey(current);
        renderedDay = today;
        const days = Array.from({ length: 7 }, (_, index) => week.shiftDayKey(today, index));
        if (selected !== "all" && !days.includes(selected)) {
          selected = "all";
        }
        const grouped = new Map(days.map((day) => [day, []]));
        for (const item of storedEpisodes(payload && payload.items)) {
          const instant = parseInstant(item.airing_at);
          if (instant > current && grouped.has(dayKey(instant))) {
            grouped.get(dayKey(instant)).push(item);
          }
        }

        updated.textContent = "";
        if (payload && Number.isFinite(parseInstant(payload.collected_at))) {
          updated.textContent = `Розклад збережено: ${this.ui.formatTime(payload.collected_at)}`;
        }

        notice.replaceChildren();
        if (readFailed && payload) {
          notice.append(element("p", "", "Не вдалося оновити розклад. Показано попередні збережені дані."));
        } else if (payload && payload.refresh_failed && payload.collected_at) {
          notice.append(
            element("p", "", "Остання спроба оновити розклад не вдалася. Показано останні збережені дані."),
          );
        }

        filters.replaceChildren();
        filters.hidden = !payload;
        content.replaceChildren();
        countdowns = [];

        if (!payload) {
          const error = element("div", "episode-schedule-empty");
          error.append(
            element("p", "", "Не вдалося отримати розклад епізодів."),
            button("Спробувати ще раз", "episode-retry", () => refresh()),
          );
          content.append(error);
          return;
        }

        const total = days.reduce((sum, day) => sum + grouped.get(day).length, 0);
        const addFilter = (key, label, detail, count) => {
          const active = selected === key;
          const filter = button("", active ? "episode-day-filter active" : "episode-day-filter", () => {
            selected = key;
            const path = key === "all"
              ? "/calendar/episodes"
              : `/calendar/episodes?day=${encodeURIComponent(key)}`;
            history.replaceState({}, "", path);
            paint();
            const restored = Array.from(filters.children).find(
              (child) => child.dataset.day === key,
            );
            if (restored) {
              restored.focus({ preventScroll: true });
            }
          });
          filter.dataset.day = key;
          filter.setAttribute("aria-pressed", active ? "true" : "false");
          filter.append(
            element("span", "episode-filter-label", label),
            element("span", "episode-filter-date", detail),
            element("span", "episode-filter-count", episodeCount(count)),
          );
          filters.append(filter);
        };
        addFilter("all", "Усі дні", "7 днів", total);
        for (const day of days) {
          const label = day === today
            ? "Сьогодні"
            : day === days[1]
              ? "Завтра"
              : week.weekdayLabelUk(day);
          addFilter(day, label, week.formatDayUk(day), grouped.get(day).length);
        }

        const visibleDays = selected === "all" ? days : [selected];
        const visibleCount = visibleDays.reduce((sum, day) => sum + grouped.get(day).length, 0);
        if (visibleCount === 0) {
          let message = "На цей день немає збережених майбутніх епізодів.";
          if (!payload.collected_at) {
            message = "Розклад епізодів ще не збережено.";
          } else if (selected === "all") {
            message = "На найближчі сім днів немає збережених майбутніх епізодів.";
          }
          content.append(element("p", "episode-schedule-empty", message));
          return;
        }

        for (const day of visibleDays) {
          const items = grouped.get(day);
          const group = element("section", "episode-day");
          const heading = element("div", "episode-day-heading");
          const title = element("h2", "");
          const date = element("time", "", `${week.weekdayLabelUk(day)}, ${week.formatDayUk(day)}`);
          date.dateTime = day;
          title.append(date);
          heading.append(title);
          if (day === today) {
            heading.append(element("span", "episode-today", "Сьогодні"));
          }
          heading.append(element("span", "episode-day-count", episodeCount(items.length)));
          group.append(heading);
          if (items.length === 0) {
            group.classList.add("is-empty");
            group.append(element("p", "episode-day-empty", "Немає збережених майбутніх епізодів."));
          } else {
            const list = element("ul", "episode-day-list");
            for (const item of items) {
              list.append(renderEpisode(item));
            }
            group.append(list);
          }
          content.append(group);
        }
      };

      const refresh = async () => {
        if (loading || generation !== this.generation) {
          return;
        }
        loading = true;
        lastFetch = Date.now();
        try {
          const next = await this.fetchSchedule();
          if (generation !== this.generation) {
            return;
          }
          payload = next;
          readFailed = false;
          setOffset();
        } catch (_error) {
          if (generation !== this.generation) {
            return;
          }
          readFailed = true;
        } finally {
          loading = false;
        }
        const focused = document.activeElement;
        const focusedDay = focused && filters.contains(focused) ? focused.dataset.day : null;
        const focusedHref = focused && content.contains(focused) && focused.tagName === "A"
          ? focused.getAttribute("href")
          : null;
        const focusedTime = focusedHref && focused.closest(".episode-airing")
          ? focused.closest(".episode-airing").querySelector("time").dateTime
          : null;
        paint();
        if (focusedDay) {
          const restored = Array.from(filters.children).find(
            (child) => child.dataset.day === focusedDay,
          );
          if (restored) {
            restored.focus({ preventScroll: true });
          }
        } else if (focusedHref) {
          const restored = Array.from(content.querySelectorAll("a")).find(
            (anchor) =>
              anchor.getAttribute("href") === focusedHref &&
              anchor.closest(".episode-airing").querySelector("time").dateTime === focusedTime,
          );
          if (restored) {
            restored.focus({ preventScroll: true });
          }
        }
      };

      paint();
      this.timer = window.setInterval(() => {
        if (generation !== this.generation || !section.isConnected) {
          return;
        }
        const current = now();
        for (const { item, row, counter } of countdowns) {
          const text = countdown(item.airing_at, current);
          if (counter.textContent !== text) {
            counter.textContent = text;
          }
          row.classList.toggle("is-elapsed", parseInstant(item.airing_at) <= current);
        }
        if (dayKey(current) !== renderedDay || Date.now() - lastFetch >= REFRESH_MS) {
          if (dayKey(current) !== renderedDay) {
            paint();
          }
          refresh();
        }
      }, 1000);
    }
  }

  const api = {
    EpisodeSchedulePage,
    parseInstant,
    dayKey,
    formatClock,
    countdown,
    storedEpisodes,
  };
  root.MvsEpisodeSchedule = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Node {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.className = "";
    this.text = "";
    this.isConnected = true;
    this.classList = {
      add: (name) => {
        this.className += ` ${name}`;
      },
      toggle: () => {},
    };
  }
  set textContent(value) {
    this.text = String(value);
    this.children = [];
  }
  get textContent() {
    return this.text + this.children.map((child) => child.textContent).join("");
  }
  append(...children) {
    this.children.push(...children);
  }
  replaceChildren(...children) {
    this.text = "";
    this.children = [...children];
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
  }
  addEventListener(name, callback) {
    this.listeners[name] = callback;
  }
  click() {
    this.listeners.click();
  }
  focus() {}
  all(className) {
    const found = this.className.split(" ").includes(className) ? [this] : [];
    return found.concat(...this.children.map((child) => child.all(className)));
  }
}

const publicDir = path.join(__dirname, "../../src/mvs_index/site/public");
const now = Date.parse("2026-12-26T10:00:00Z");

async function render(counts) {
  const items = [];
  counts.forEach((count, day) => {
    for (let index = 0; index < count; index += 1) {
      items.push({
        title_en: `Title ${items.length + 1}`,
        episode: index + 1,
        media_id: items.length + 1,
        airing_at: new Date(now + (day * 24 + 1) * 3600 * 1000).toISOString(),
      });
    }
  });
  const location = { search: "" };
  class FixedDate extends Date {
    constructor(...args) {
      super(...(args.length ? args : [now]));
    }
    static now() {
      return now;
    }
  }
  const context = vm.createContext({
    Date: FixedDate,
    Intl,
    URLSearchParams,
    location,
    history: {
      replaceState(_state, _title, url) {
        location.search = url.includes("?") ? url.slice(url.indexOf("?")) : "";
      },
    },
    document: {
      activeElement: null,
      createElement: (tag) => new Node(tag),
    },
    window: {
      setInterval: () => 1,
      clearInterval: () => {},
    },
    fetch: async () => ({
      ok: true,
      json: async () => ({
        as_of: new Date(now).toISOString(),
        collected_at: new Date(now).toISOString(),
        items,
      }),
    }),
  });
  for (const file of ["calendar-week.js", "episode-schedule.js"]) {
    vm.runInContext(fs.readFileSync(path.join(publicDir, file), "utf8"), context);
  }
  const page = new context.MvsEpisodeSchedule.EpisodeSchedulePage({
    week: context.MvsCalendarWeek,
    link: () => new Node("a"),
    titleId: () => null,
    poster: () => new Node("div"),
    readStatus: async () => null,
    setUpdated: () => {},
    formatTime: (value) => value,
  });
  const view = new Node("main");
  await page.render(view);
  return { page, view, location };
}

const texts = (view, className) => view.all(className).map((node) => node.textContent);

async function main() {
  const cases = [
    [0, "0 епізодів"],
    [1, "1 епізод"],
    [2, "2 епізоди"],
    [3, "3 епізоди"],
    [4, "4 епізоди"],
    [5, "5 епізодів"],
    [7, "7 епізодів"],
    [11, "11 епізодів"],
    [12, "12 епізодів"],
    [13, "13 епізодів"],
    [14, "14 епізодів"],
    [21, "21 епізод"],
    [22, "22 епізоди"],
    [24, "24 епізоди"],
    [25, "25 епізодів"],
    [101, "101 епізод"],
    [111, "111 епізодів"],
    [112, "112 епізодів"],
    [114, "114 епізодів"],
    [121, "121 епізод"],
  ];
  for (let start = 0; start < cases.length; start += 7) {
    const batch = cases.slice(start, start + 7);
    const { page, view, location } = await render(batch.map(([count]) => count));
    const expected = batch.map(([, text]) => text);
    while (expected.length < 7) expected.push("0 епізодів");
    assert.deepEqual(texts(view, "episode-filter-count").slice(1), expected);
    assert.deepEqual(texts(view, "episode-day-count"), expected);

    for (let day = 0; day < 7; day += 1) {
      const filter = view.all("episode-day-filter")[day + 1];
      const key = filter.dataset.day;
      filter.click();
      assert.equal(location.search, `?day=${key}`);
      if (day < batch.length && batch[day][0] > 0) {
        assert.deepEqual(texts(view, "episode-day-count"), [expected[day]]);
        assert.equal(view.all("episode-airing").length, batch[day][0]);
      } else {
        assert.equal(view.all("episode-airing").length, 0);
        assert.equal(view.all("episode-schedule-empty").length, 1);
      }
    }
    view.all("episode-day-filter")[0].click();
    assert.equal(location.search, "");
    assert.equal(
      view.all("episode-airing").length,
      batch.reduce((sum, [count]) => sum + count, 0),
    );
    page.stop();
  }

  for (const [count, text] of [
    [1, "1 епізод"],
    [3, "3 епізоди"],
    [11, "11 епізодів"],
    [21, "21 епізод"],
  ]) {
    const { page, view } = await render([count]);
    assert.equal(texts(view, "episode-filter-count")[0], text);
    page.stop();
  }
  console.log("episode schedule counts ok");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

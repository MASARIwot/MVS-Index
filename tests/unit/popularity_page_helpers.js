const assert = require("assert");

function node(tag) {
  return {
    tag,
    attributes: {},
    children: [],
    textContent: "",
    setAttribute(key, value) { this.attributes[key] = value; },
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    addEventListener() {},
    getBoundingClientRect() { return { width: 640 }; },
  };
}

global.document = {
  createElement: node,
  createElementNS: (_namespace, tag) => node(tag),
};

const api = require("../../src/mvs_index/site/public/popularity-page.js");

assert.strictEqual(api.number(null), "Немає даних");
assert.strictEqual(api.number(0), "0");
assert.strictEqual(api.signed(-12), "−12");
assert.strictEqual(api.signed(12), "+12");
assert.strictEqual(api.categoryLabel("format", { unknown: true, label: "" }), "Невідомо");
assert.strictEqual(api.categoryLabel("format", { unknown: false, label: "TV" }), "Телесеріал");

const history = [
  { day: "2026-12-23", total: 100, title_count: 1 },
  { day: "2026-12-24", total: 0, title_count: 1 },
  { day: "2026-12-27", total: 150, title_count: 2 },
];
const chart = new api.PopularityChart(history, "2026-12-27", () => {});
chart.draw();
const svg = chart.host.children[0];
const path = svg.children.find((child) => child.tag === "path").attributes.d;
assert.deepStrictEqual(
  path.trim().split(" ").map((command) => command[0]),
  ["M", "L", "M"],
);
const points = svg.children.filter((child) => child.tag === "g");
assert.deepStrictEqual(
  points.map((point) => point.attributes["data-day"]),
  history.map((point) => point.day),
);

const single = new api.PopularityChart([history[1]], history[1].day, () => {});
single.draw();
const singlePath = single.host.children[0].children.find((child) => child.tag === "path");
assert.ok(!singlePath.attributes.d.includes("NaN"));
assert.ok(singlePath.attributes.d.startsWith("M"));

console.log("popularity page helpers ok");

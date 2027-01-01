const assert = require("node:assert/strict");
const { renderTitleDetails } = require("../../src/mvs_index/site/public/title-details.js");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.className = "";
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.content = "";
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  prepend(...nodes) {
    this.children.unshift(...nodes);
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
  }
  set textContent(value) {
    this.content = String(value);
    this.children = [];
  }
  get textContent() {
    return this.content + this.children.map((child) => child.textContent).join(" ");
  }
  set innerHTML(value) {
    throw new Error("HTML rendering is not allowed");
  }
}

const document = {
  createElement: (tag) => new Element(tag),
  createTextNode: (value) => {
    const node = new Element("#text");
    node.textContent = value;
    return node;
  },
};
const render = (details) =>
  renderTitleDetails(details, document, (id) => `/titles/${id}`);

function find(node, predicate) {
  return [
    ...(predicate(node) ? [node] : []),
    ...node.children.flatMap((child) => find(child, predicate)),
  ];
}

for (const empty of [undefined, null, {}, { description: " ", genres: [], studios: [], relations: [] }]) {
  assert.equal(render(empty), null);
}

const unsafe = '<img src="x" onerror="alert(1)">';
const full = render({
  description: unsafe,
  genres: ["Drama", "Custom genre"],
  average_score: 0,
  studios: [{ anilist_id: 11, name: "MADHOUSE" }],
  format: "TV",
  season: "FALL",
  season_year: 2026,
  status: "FINISHED",
  episodes: 12,
  relations: [
    { type: "PREQUEL", anilist_id: 99, name: "Previous", title_id: 7 },
    { type: "SEQUEL", anilist_id: 101, name: "Unstored sequel" },
    { type: "ADAPTATION", anilist_id: 102, name: "Adaptation" },
  ],
});
assert.equal(full.children[0].textContent, "Про тайтл");
assert.equal(find(full, (node) => node.tag === "p")[0].textContent, unsafe);
assert.equal(find(full, (node) => node.tag === "img").length, 0);
for (const expected of [
  "Драма", "Custom genre", "0 / 100", "MADHOUSE", "Телесеріал",
  "Осінь 2026", "Завершено", "Кількість епізодів", "12",
  "Попередній сезон", "Наступний сезон", "Unstored sequel",
]) {
  assert.ok(full.textContent.includes(expected), expected);
}
assert.ok(!full.textContent.includes("Adaptation"));
const links = find(full, (node) => node.tag === "a");
assert.equal(links.length, 2);
assert.equal(links[0].href, "/studios/11");
assert.equal(links[0].textContent, "MADHOUSE");
assert.equal(links[1].href, "/titles/7");
assert.equal(links[1].textContent, "Previous");
assert.equal(
  find(full, (node) => node.dataset.anilistStudioId === "11")[0].textContent,
  "MADHOUSE",
);

const partial = render({
  season_year: 2027,
  description: null,
  average_score: null,
  episodes: null,
  studios: [{ name: "No identifier" }],
});
assert.deepEqual(
  find(partial, (node) => node.tag === "dt").map((node) => node.textContent),
  ["Сезон"],
);
assert.ok(partial.textContent.includes("2027"));
assert.ok(!/null|undefined|NaN/.test(partial.textContent));
assert.equal(find(partial, (node) => node.className === "title-details-relations").length, 0);

const production = renderTitleDetails(
  {
    studios: [{ anilist_id: 11, name: "MADHOUSE" }],
    other_studios: [
      { anilist_id: 11, name: "MADHOUSE" },
      { anilist_id: 20, name: "KADOKAWA" },
      { anilist_id: 20, name: "Duplicate" },
      { anilist_id: 21, name: "KADOKAWA" },
      { anilist_id: 22, name: unsafe },
      { anilist_id: 23, name: "Toho" },
      { anilist_id: 24, name: "Aniplex" },
      { anilist_id: 25, name: "Netflix" },
    ],
  },
  document,
  (id) => `/titles/${id}`,
  (id) => `/demo/studios/${id}`,
);
assert.ok(production.textContent.includes("Інші виробничі компанії"));
assert.ok(!production.textContent.includes("Duplicate"));
assert.equal(find(production, (node) => node.tag === "img").length, 0);
const productionLinks = find(production, (node) => node.tag === "a");
assert.deepEqual(
  productionLinks.map((node) => node.href),
  [11, 20, 21, 22, 23, 24, 25].map((id) => `/demo/studios/${id}`),
);
const others = find(production, (node) => node.className === "title-details-others")[0];
assert.equal(others.children[1].children.length, 4);
const more = find(production, (node) => node.tag === "details");
assert.equal(more.length, 1);
assert.equal(find(more[0], (node) => node.tag === "a").length, 2);
assert.equal(
  find(render({ other_studios: [{ anilist_id: 20, name: "KADOKAWA" }] }),
    (node) => node.tag === "details").length,
  0,
);


const { renderTitleDetailParts } = require("../../src/mvs_index/site/public/title-details.js");
const split = renderTitleDetailParts(
  {
    description: "Description",
    genres: ["Drama"],
    format: "TV",
    episodes: 12,
    start_date: "2020-01-02",
    other_studios: [{ anilist_id: 20, name: "KADOKAWA" }],
    relations: [{ type: "SEQUEL", name: "Next season" }],
    provenance: {
      description: { source: "anilist", name: "AniList", url: "https://anilist.co/anime/1" },
      genres: { source: "wikidata", name: "Wikidata", url: "https://www.wikidata.org/wiki/Q1" },
      episodes: { source: "wikidata", name: "Wikidata", url: "https://www.wikidata.org/wiki/Q1" },
    },
  },
  document,
  (id) => `/titles/${id}`,
);
assert.ok(split.summary.textContent.includes("Телесеріал"));
assert.ok(split.summary.textContent.includes("Драма"));
assert.ok(!split.summary.textContent.includes("Description"));
for (const expected of ["Description", "02.01.2020", "KADOKAWA", "Next season"]) {
  assert.ok(split.overview.textContent.includes(expected), expected);
}
assert.equal(find(split.overview, (node) => node.tag === "details").length, 1);
assert.deepEqual(split.sources.map((source) => source.source), ["anilist", "wikidata"]);
assert.equal(find(split.summary, (node) => node.className === "source-credit").length, 2);
assert.equal(renderTitleDetailParts(null, document, () => "/"), null);
const localized = renderTitleDetailParts(
  {
    description: "Опис",
    description_lang: "uk",
    provenance: { description: { source: "mikai", name: "Mikai", url: "https://mikai.me" } },
  },
  document,
  (id) => `/titles/${id}`,
);
assert.equal(find(localized.overview, (node) => node.tag === "p")[0].lang, "uk");
assert.equal(find(localized.overview, (node) => node.className === "source-credit").length, 0);
console.log("title details helpers ok");

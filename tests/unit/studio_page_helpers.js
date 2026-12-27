const assert = require("node:assert/strict");
const { StudioPage } = require("../../src/mvs_index/site/public/studio-page.js");

class Element {
  constructor(tag, className = "", content = "") {
    this.tag = tag;
    this.className = className;
    this.content = content;
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.classList = { add: (name) => { this.className += ` ${name}`; } };
  }
  append(...nodes) { this.children.push(...nodes); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener() {}
  get textContent() {
    return this.content + this.children.map((child) => child.textContent).join(" ");
  }
  set innerHTML(_value) { throw new Error("HTML rendering is not allowed"); }
}

function find(node, predicate) {
  return [
    ...(predicate(node) ? [node] : []),
    ...node.children.flatMap((child) => find(child, predicate)),
  ];
}

const page = new StudioPage({
  element: (tag, className, content) => new Element(tag, className, content),
  link: (href, content, className) => {
    const node = new Element("a", className, content);
    node.href = href;
    return node;
  },
  card: () => new Element("section", "card"),
  titlePath: (id) => `/titles/${id}`,
  titleName: (title) => title.name_uk || title.name_en,
  posterPath: (path) => typeof path === "string" && path.startsWith("/posters/"),
  homePath: "/",
});

const unsafe = "<script>alert(1)</script>";
const rendered = page.render({
  anilist_id: 7,
  name: unsafe,
  titles: [
    { id: 1, name_uk: "Перший", is_main: true, poster_url: "/posters/1.jpg" },
    { id: 2, name_en: unsafe, is_main: false, poster_url: "https://example.com/x.jpg" },
  ],
});
assert.equal(rendered.dataset.anilistStudioId, "7");
assert.deepEqual(
  find(rendered, (node) => node.tag === "a").map((node) => node.href),
  ["/", "/titles/1", "/titles/2"],
);
assert.equal(find(rendered, (node) => node.tag === "img").length, 1);
assert.equal(find(rendered, (node) => node.tag === "script").length, 0);
assert.ok(rendered.textContent.includes(unsafe));
assert.ok(rendered.textContent.includes("Як основна анімаційна студія"));
assert.ok(rendered.textContent.includes("Як інша виробнича компанія"));
assert.ok(page.render(null).textContent.includes("Студію не знайдено"));

"""Japanese Wikipedia articles collected through the MediaWiki API."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import quote

from mvs_index.collection.errors import ProviderError
from mvs_index.sources.base import FetchContext, SourceProvider, SourceResult
from mvs_index.sources.domain import WEEK, TrackedTitle, as_dict, as_list, numeric_id
from mvs_index.sources.http import SourceHttpClient
from mvs_index.sources.japanese_domain import (
    JapaneseLinks,
    JapaneseMatch,
    JapaneseRecord,
    compatible,
    distinct,
    japanese_mapping_key,
    media_wiki_error,
    normalize,
    original,
    short_excerpt,
    title_names,
    year_of,
)
from mvs_index.sources.madb import JapaneseLinkProvider

API_URL = "https://ja.wikipedia.org/w/api.php"

ANIME_TEMPLATES = {
    "infobox animanga/tvanime": ("TV", "TV_SHORT"),
    "infobox animanga/ova": ("OVA",),
    "infobox animanga/webanime": ("ONA",),
    "infobox animanga/movie": ("MOVIE",),
    "infobox animanga/anime": ("TV", "TV_SHORT", "OVA", "ONA", "SPECIAL", "MOVIE"),
    "infobox film": ("MOVIE",),
    "infobox 映画": ("MOVIE",),
    "基礎情報 映画": ("MOVIE",),
    "infobox television": ("TV", "TV_SHORT"),
    "基礎情報 テレビ番組": ("TV", "TV_SHORT"),
}
HEADER_TEMPLATES = {"infobox animanga/header"}
ORIGINAL_TEMPLATES = {
    "infobox animanga/manga",
    "infobox animanga/novel",
    "infobox 漫画",
    "infobox 小説",
}
CREATOR_FIELDS = ("原作", "作者", "原作者", "総監督", "監督", "監督名")
PUBLISHER_FIELDS = ("出版社", "出版元", "発売元", "出版")
TITLE_FIELDS = ("タイトル", "作品名", "番組名")


@dataclass
class Infobox:
    name: str
    fields: dict[str, str] = field(default_factory=dict)


def split_top_level(value: str) -> list[str]:
    parts: list[str] = []
    braces = brackets = 0
    start = 0
    index = 0
    while index < len(value):
        pair = value[index : index + 2]
        if pair == "{{":
            braces += 1
            index += 2
        elif pair == "}}":
            braces = max(0, braces - 1)
            index += 2
        elif pair == "[[":
            brackets += 1
            index += 2
        elif pair == "]]":
            brackets = max(0, brackets - 1)
            index += 2
        else:
            if value[index] == "|" and braces == 0 and brackets == 0:
                parts.append(value[start:index])
                start = index + 1
            index += 1
    parts.append(value[start:])
    return parts


def infoboxes(wikitext: str) -> list[Infobox]:
    text = re.sub(r"<!--.*?(?:-->|$)", "", wikitext, flags=re.DOTALL)
    result: list[tuple[int, Infobox]] = []
    stack: list[int] = []
    for token in re.finditer(r"\{\{|\}\}", text):
        if token.group() == "{{":
            stack.append(token.end())
            continue
        if not stack:
            continue
        start = stack.pop()
        body = text[start : token.start()]
        parts = split_top_level(body)
        name = parts[0].strip().replace("_", " ").casefold()
        if (
            name not in ANIME_TEMPLATES
            and name not in HEADER_TEMPLATES
            and name not in ORIGINAL_TEMPLATES
        ):
            continue
        fields: dict[str, str] = {}
        for part in parts[1:]:
            key, separator, value = part.partition("=")
            if separator and value.strip():
                fields[key.strip()] = value.strip()
        result.append((start, Infobox(name, fields)))
    return [item for _, item in sorted(result, key=lambda entry: entry[0])]


def plain_wiki(value: str) -> str:
    text = re.sub(r"<!--.*?(?:-->|$)", "", value, flags=re.DOTALL)
    text = re.sub(r"<ref\b[^>]*/\s*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<ref\b[^>]*>.*?(?:</ref>|$)", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)

    def template(match: re.Match[str]) -> str:
        parts = match.group(1).split("|")
        name = parts[0].strip().casefold()
        if name in ("efn", "efn2", "sfn", "refnest", "注", "cite", "cite web"):
            return ""
        if name in (
            "plainlist",
            "ubl",
            "unbulleted list",
            "flatlist",
            "hlist",
            "br separated entries",
        ):
            return "\n".join(part for part in parts[1:] if "=" not in part)
        if name in ("ill", "ill2", "仮リンク", "リンク", "interlanguage link"):
            return parts[1] if len(parts) > 1 else ""
        if name in ("lang", "nowrap", "small", "nobold"):
            return parts[-1] if len(parts) > 1 else ""
        return ""

    for _ in range(10):
        updated = re.sub(r"\{\{([^{}]*)\}\}", template, text)
        if updated == text:
            break
        text = updated
    text = re.sub(r"\[\[(?:ファイル|File|画像|Image):.*?\]\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\[\[([^\[\]]+)\]\]", lambda m: m.group(1).split("|")[-1], text)
    text = re.sub(r"\[https?://[^\s\]]+(?:\s+([^\]]+))?\]", lambda m: m.group(1) or "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("'''", "").replace("''", "")
    lines = [re.sub(r"^\s*[*#:;]+\s*", "", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def credit_lines(value: str) -> list[str]:
    return distinct([line.strip() for line in plain_wiki(value).splitlines()])


def base_title(value: str) -> str:
    return re.sub(
        r"\s*\((?:アニメ|テレビアニメ|映画|アニメ映画|OVA|Webアニメ|テレビシリーズ|\d{4}年の映画)\)\s*$",
        "",
        value,
    ).strip()


@dataclass
class WikipediaArticle:
    record: JapaneseRecord
    wikidata_id: str | None
    disambiguation: bool
    anime: bool
    boxes: list[Infobox]
    english_titles: list[str]


def parse_article(page: dict[str, Any]) -> WikipediaArticle | None:
    page_id = numeric_id(page.get("pageid"))
    title = original(page.get("title"))
    if page_id is None or title is None or page.get("missing") or page.get("ns", 0) != 0:
        return None
    props = as_dict(page.get("pageprops"))
    wikitext = ""
    revision: int | None = None
    for item in as_list(page.get("revisions")):
        rev = as_dict(item)
        content = as_dict(as_dict(rev.get("slots")).get("main")).get("content")
        if isinstance(content, str):
            wikitext = content.replace("\x00", "")
        if isinstance(rev.get("revid"), int):
            revision = rev["revid"]
    if revision is None and isinstance(page.get("lastrevid"), int):
        revision = page["lastrevid"]
    boxes = infoboxes(wikitext)
    extract = original(page.get("extract"))
    description = short_excerpt(extract) or original(page.get("description"))
    english = distinct(
        [
            original(as_dict(link).get("title"))
            for link in as_list(page.get("langlinks"))
            if as_dict(link).get("lang") == "en"
        ]
    )
    aliases = [base_title(title)]
    for link in english:
        aliases.extend([link, re.sub(r"\s*\([^)]*\)\s*$", "", link)])
    first = description or ""
    # Japanese introductions often give the English or romanized title in parentheses.
    lead = re.match(r"\s*[『「]([^』」]+)[』」]\s*(?:[（(]([^）)]*)[）)])?", first)
    if lead:
        aliases.append(lead.group(1))
        if lead.group(2):
            for part in re.split(r"[、,]", lead.group(2)):
                part = re.sub(r"^\s*(?:英語|英題|英名)\s*[:：]\s*", "", part).strip()
                if part and re.search(r"[A-Za-z]", part):
                    aliases.append(part)

    anime_boxes = [box for box in boxes if box.name in ANIME_TEMPLATES]
    summary = " ".join([first, str(page.get("description") or "")])
    anime = "アニメ" in summary or any(
        box.name.startswith("infobox animanga/") and box.name in ANIME_TEMPLATES for box in boxes
    )
    stored_boxes = []
    for box in boxes:
        selected = {
            key: value.replace("\x00", "")
            for key, value in box.fields.items()
            if key in (*TITLE_FIELDS, *CREATOR_FIELDS, *PUBLISHER_FIELDS)
        }
        if selected:
            stored_boxes.append({"template": box.name, "fields": selected})
    record = JapaneseRecord(
        external_id=page_id,
        url="https://ja.wikipedia.org/wiki/" + quote(title.replace(" ", "_"), safe=""),
        titles=[title],
        description=description,
        aliases=distinct(aliases),
        original={
            "title": title,
            "extract": description,
            "infoboxes": stored_boxes,
            "revision_id": revision,
            "revision_url": (
                f"https://ja.wikipedia.org/w/index.php?oldid={revision}" if revision else None
            ),
        },
    )
    return WikipediaArticle(
        record=record,
        wikidata_id=original(props.get("wikibase_item")),
        disambiguation="disambiguation" in props,
        anime=anime,
        boxes=anime_boxes
        + [box for box in boxes if box.name in HEADER_TEMPLATES | ORIGINAL_TEMPLATES],
        english_titles=english,
    )


def article_format_compatible(article: WikipediaArticle, title: TrackedTitle) -> bool:
    formats = tuple(
        dict.fromkeys(fmt for box in article.boxes for fmt in ANIME_TEMPLATES.get(box.name, ()))
    )
    return compatible(title, replace(article.record, formats=formats))


def article_for_title(article: WikipediaArticle, title: TrackedTitle) -> JapaneseRecord:
    boxes = [box for box in article.boxes if box.name in ANIME_TEMPLATES]
    headers = [box for box in article.boxes if box.name in HEADER_TEMPLATES]
    if title.format:
        matching = [box for box in boxes if title.format in ANIME_TEMPLATES[box.name]]
        if matching:
            boxes = matching
        elif boxes:
            boxes = []
    if len(boxes) > 1 and title.year:
        dated = [
            box
            for box in boxes
            if any(
                year_of(plain_wiki(box.fields.get(key, ""))) == title.year
                for key in ("放送開始", "開始", "公開", "封切日", "発売日", "配信開始", "公開日")
            )
        ]
        if dated:
            boxes = dated

    creators: list[str] = []
    publishers: list[str] = []
    titles = list(article.record.titles)
    if len(boxes) == 1:
        chosen = [boxes[0]]
    elif len(boxes) > 1:
        # Several adaptations share the article. Keep only credits common to all of them.
        chosen = []
    else:
        chosen = []

    for box in [*headers, *chosen]:
        for key in TITLE_FIELDS:
            value = plain_wiki(box.fields.get(key, ""))
            if value:
                titles.extend(value.splitlines()[:1])
    for box in chosen:
        for key in CREATOR_FIELDS:
            if key in box.fields:
                creators.extend(f"[{key}] {value}" for value in credit_lines(box.fields[key]))
        for key in PUBLISHER_FIELDS:
            if key in box.fields:
                publishers.extend(credit_lines(box.fields[key]))
    if len(boxes) > 1:
        for key in CREATOR_FIELDS:
            common = [credit_lines(box.fields.get(key, "")) for box in boxes]
            for value in common[0]:
                if all(value in other for other in common[1:]):
                    creators.append(f"[{key}] {value}")
        for key in PUBLISHER_FIELDS:
            common = [credit_lines(box.fields.get(key, "")) for box in boxes]
            for value in common[0]:
                if all(value in other for other in common[1:]):
                    publishers.append(value)

    # The first original-work infobox describes the source manga or novel.
    original_work = next((box for box in article.boxes if box.name in ORIGINAL_TEMPLATES), None)
    if original_work is not None:
        if not creators:
            for key in CREATOR_FIELDS:
                if key in original_work.fields:
                    creators.extend(
                        f"[{key}] {value}" for value in credit_lines(original_work.fields[key])
                    )
        for key in PUBLISHER_FIELDS:
            if key in original_work.fields:
                publishers.extend(
                    f"[原作] {value}" for value in credit_lines(original_work.fields[key])
                )

    return replace(
        article.record,
        titles=distinct(titles),
        creators=distinct(creators),
        publishers=distinct(publishers),
    )


class JapaneseWikipediaProvider(SourceProvider):
    name = "jawikipedia"
    batch_size = 5
    refresh_interval = WEEK
    stores_japanese = True

    def __init__(self, http: SourceHttpClient, links: JapaneseLinkProvider) -> None:
        self._http = http
        self._links = links

    def applicable(self, title: TrackedTitle) -> bool:
        return True

    def mapping_key(self, title: TrackedTitle) -> str:
        return japanese_mapping_key(title)

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        links = await self._links.load(titles, context.now)
        requested: dict[int, list[str]] = {}
        for title in titles:
            link = links.get(title.id, JapaneseLinks())
            if link.wikipedia_title:
                names = [link.wikipedia_title]
            else:
                names = title_names(title, link)
                japanese = [
                    name for name in names if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", name)
                ]
                names = distinct(
                    [
                        *names,
                        *[
                            f"{name} ({suffix})"
                            for name in (japanese or names[:1])[:2]
                            for suffix in ("アニメ", "映画")
                        ],
                    ]
                )
            requested[title.id] = [name for name in names if self._valid_title(name)]

        articles, resolved = await self._pages(
            distinct([name for names in requested.values() for name in names])
        )
        result: dict[int, SourceResult] = {}
        for title in titles:
            link = links.get(title.id, JapaneseLinks())
            found = {
                resolved[name]: articles[resolved[name]]
                for name in requested[title.id]
                if name in resolved and resolved[name] in articles
            }
            match = self._match(title, link, list(found.values()), requested[title.id], resolved)
            if match.status == "unmatched" and not link.wikipedia_title and not link.ambiguous:
                names = title_names(title, link)
                query = link.japanese_title or next(
                    (name for name in names if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", name)),
                    title.name_en,
                )
                if query.strip():
                    search = await self._search(query)
                    searched, _ = await self._pages(search)
                    candidates = list({**found, **searched}.values())
                    match = self._match(title, link, candidates, [], {})
            result[title.id] = SourceResult(japanese=match)

        # Some articles place their anime infoboxes after the introductory section.
        missing_credits = distinct(
            [
                match.records[0].titles[0]
                for item in result.values()
                if (match := item.japanese) is not None
                and match.status == "matched"
                and not any(
                    box.get("template") in ANIME_TEMPLATES
                    for box in as_list(match.records[0].original.get("infoboxes"))
                )
            ]
        )
        if missing_credits:
            full, _ = await self._pages(missing_credits, full=True)
            for title in titles:
                match = result[title.id].japanese
                if match is None or match.status != "matched":
                    continue
                article = full.get(match.records[0].external_id)
                if article is not None and not article.disambiguation:
                    previous = match.records[0]
                    updated = article_for_title(article, title)
                    # Keep the mapping tied to the same Wikidata entity.
                    link = links.get(title.id, JapaneseLinks())
                    if link.wikidata_id and article.wikidata_id != link.wikidata_id:
                        continue
                    if updated.external_id == previous.external_id:
                        if match.reason != "identifier" and not article_format_compatible(
                            article, title
                        ):
                            result[title.id] = SourceResult(
                                japanese=JapaneseMatch.unmatched(
                                    [updated], "different_format_or_year"
                                )
                            )
                            continue
                        result[title.id] = SourceResult(
                            japanese=JapaneseMatch.matched(updated, match.reason or "exact_title")
                        )
        return result

    def _match(
        self,
        title: TrackedTitle,
        link: JapaneseLinks,
        articles: list[WikipediaArticle],
        requested: list[str],
        resolved: dict[str, str],
    ) -> JapaneseMatch:
        if link.wikipedia_title and not link.ambiguous:
            linked = [
                article
                for article in articles
                if not article.disambiguation
                and (
                    article.wikidata_id == link.wikidata_id
                    or (
                        article.wikidata_id is None
                        and article.record.titles[0] == link.wikipedia_title
                    )
                )
            ]
            if len(linked) == 1:
                return JapaneseMatch.matched(article_for_title(linked[0], title), "identifier")
            if len(linked) > 1:
                return JapaneseMatch.ambiguous(
                    [article_for_title(article, title) for article in linked],
                    "multiple_candidates",
                )
            return JapaneseMatch.unmatched(
                [article_for_title(article, title) for article in articles],
                "identifier_not_found",
            )

        names = {normalize(name) for name in title_names(title, link)}
        redirected = {
            resolved[name]
            for name in requested
            if name in resolved and normalize(base_title(name)) in names
        }
        candidates: list[WikipediaArticle] = []
        rejected: list[WikipediaArticle] = []
        for article in articles:
            exact = bool(names & article.record.names()) or article.record.external_id in redirected
            if not exact:
                continue
            if article.disambiguation:
                rejected.append(article)
                continue
            if link.wikidata_id and article.wikidata_id != link.wikidata_id:
                rejected.append(article)
                continue
            if not article.anime:
                rejected.append(article)
                continue
            if not article_format_compatible(article, title):
                rejected.append(article)
                continue
            candidates.append(article)

        if link.ambiguous:
            return JapaneseMatch.ambiguous(
                [article_for_title(article, title) for article in [*candidates, *rejected]],
                "ambiguous_wikidata",
            )
        if len(candidates) == 1:
            return JapaneseMatch.matched(article_for_title(candidates[0], title), "exact_title")
        if len(candidates) > 1:
            return JapaneseMatch.ambiguous(
                [article_for_title(article, title) for article in candidates],
                "multiple_candidates",
            )
        if any(article.disambiguation for article in rejected):
            return JapaneseMatch.ambiguous(
                [article_for_title(article, title) for article in rejected],
                "disambiguation",
            )
        return JapaneseMatch.unmatched(
            [article_for_title(article, title) for article in rejected],
            "unconfirmed_article" if rejected else "not_found",
        )

    @staticmethod
    def _valid_title(value: str) -> bool:
        return (
            bool(value.strip())
            and len(value.encode("utf-8")) <= 255
            and not any(char in value for char in "|#<>[]{}\n\r")
        )

    async def _query(self, params: dict[str, str | int]) -> dict[str, Any]:
        return media_wiki_error(
            self.name,
            await self._http.json(
                API_URL,
                form={
                    "action": "query",
                    "format": "json",
                    "formatversion": "2",
                    "maxlag": "5",
                    **{key: str(value) for key, value in params.items()},
                },
                accept="application/json",
            ),
        )

    async def _search(self, query: str) -> list[str]:
        payload = await self._query(
            {
                "list": "search",
                "srsearch": query[:200],
                "srnamespace": 0,
                "srlimit": 5,
                "srprop": "",
            }
        )
        body = payload.get("query")
        if not isinstance(body, dict) or not isinstance(body.get("search"), list):
            raise ProviderError("jawikipedia: unusable search response")
        return distinct(
            [
                title
                for item in body["search"]
                if (title := original(as_dict(item).get("title"))) is not None
                and self._valid_title(title)
            ]
        )

    async def _pages(
        self, names: list[str], *, full: bool = False
    ) -> tuple[dict[str, WikipediaArticle], dict[str, str]]:
        articles: dict[str, WikipediaArticle] = {}
        resolved: dict[str, str] = {}
        size = 5 if full else 20
        for start in range(0, len(names), size):
            chunk = names[start : start + size]
            pages: dict[str, dict[str, Any]] = {}
            aliases: dict[str, str] = {}
            continuation: dict[str, str | int] = {}
            for _ in range(10):
                payload = await self._query(
                    {
                        "titles": "|".join(chunk),
                        "prop": "extracts|description|pageprops|info|revisions|langlinks",
                        "exintro": 1,
                        "explaintext": 1,
                        "exlimit": 20,
                        "ppprop": "wikibase_item|disambiguation",
                        "rvprop": "ids|content",
                        "rvslots": "main",
                        **({} if full else {"rvsection": 0}),
                        "lllang": "en",
                        "lllimit": 20,
                        "redirects": 1,
                        **continuation,
                    }
                )
                body = payload.get("query")
                if not isinstance(body, dict):
                    raise ProviderError("jawikipedia: unusable article response")
                for kind in ("normalized", "redirects"):
                    for item in as_list(body.get(kind)):
                        entry = as_dict(item)
                        if isinstance(entry.get("from"), str) and isinstance(entry.get("to"), str):
                            aliases[entry["from"]] = entry["to"]
                for item in as_list(body.get("pages")):
                    page = as_dict(item)
                    title = page.get("title")
                    if isinstance(title, str):
                        pages.setdefault(title, {}).update(page)
                following = payload.get("continue")
                if not following:
                    break
                if not isinstance(following, dict):
                    raise ProviderError("jawikipedia: unusable continuation")
                continuation = {
                    str(key): value
                    for key, value in following.items()
                    if isinstance(value, (str, int))
                }
            else:
                raise ProviderError("jawikipedia: too many continuation requests")

            by_title: dict[str, str] = {}
            for title, page in pages.items():
                article = parse_article(page)
                if article is not None:
                    articles[article.record.external_id] = article
                    by_title[title] = article.record.external_id
            for name in chunk:
                current = name
                for _ in range(5):
                    if current not in aliases or aliases[current] == current:
                        break
                    current = aliases[current]
                if current in by_title:
                    resolved[name] = by_title[current]
        return articles, resolved

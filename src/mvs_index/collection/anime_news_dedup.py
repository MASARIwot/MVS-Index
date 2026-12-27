"""Identify equivalent anime news links and repeated headlines."""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit

DUPLICATE_HEADLINE_WINDOW = timedelta(days=3)
_TRACKING_PARAMETERS = {"fbclid", "gclid", "mc_cid", "mc_eid", "igshid"}


def canonical_news_url(url: str) -> str:
    """Comparison key only. The publisher's original link remains stored."""
    try:
        parsed = urlsplit(url.strip())
        host = (parsed.hostname or "").lower().removeprefix("www.")
        port = parsed.port
    except ValueError:
        return url
    if not host:
        return url
    if port is not None and not (
        (parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443)
    ):
        host = f"{host}:{port}"
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_PARAMETERS
    ]
    path = parsed.path.rstrip("/")
    return host + path + ("?" + urlencode(query) if query else "")


def normalized_news_headline(headline: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(headline)).casefold()
    text = re.sub(r"['’]", "", text)
    return " ".join(re.findall(r"[^\W_]+", text, flags=re.UNICODE))


_NUMBERS = {
    "first": "1",
    "second": "2",
    "third": "3",
    "fourth": "4",
    "fifth": "5",
    "sixth": "6",
    "seventh": "7",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
}
_STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "from",
        "with",
        "by",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "gets",
        "get",
        "getting",
        "will",
        "its",
        "it",
        "this",
        "that",
        "new",
        "more",
        "anime",
        "animes",
        "tv",
        "series",
        "manga",
        "film",
        "films",
        "movie",
        "movies",
        "after",
        "reveals",
        "reveal",
        "revealed",
        "unveils",
        "unveil",
        "unveiled",
        "announces",
        "announce",
        "announced",
        "shares",
        "share",
        "drops",
        "confirms",
        "confirm",
        "confirmed",
        "sets",
        "set",
        "streams",
        "stream",
        "adaptation",
    ]
)
_SYNONYMS = {
    "trailers": "trailer",
    "video": "trailer",
    "videos": "trailer",
    "pv": "trailer",
    "pv2": "trailer",
    "members": "member",
    "songs": "song",
}
_IGNORED = frozenset({"promo", "promotional"})


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", html.unescape(html.unescape(text))).casefold()
    return "".join(char for char in text if not unicodedata.combining(char))


@dataclass(frozen=True)
class _Signature:
    words: tuple[str, ...]
    tokens: frozenset[str]
    lead: str | None
    seasons: frozenset[str]
    installments: tuple[frozenset[str], ...]
    subject: frozenset[str] = frozenset()
    announcement: str | None = None


_SUBJECT_END = re.compile(
    r"\s+[—–‒-]\s+|:\s|"
    r"\b(?:tv anime|anime|manga|season|final season|gets|get|reveals|unveils|announces|"
    r"streams|will|is getting|vai|estreou|ganha|spinoff|spin-off|trailer|film)\b|"
    r"\b(?:\d+(?:st|nd|rd|th)?|first|second|third|fourth|fifth)\s+season\b"
)


def _words(text: str) -> tuple[str, ...]:
    cleaned = re.sub(r"['’]s\b", "", text).replace("spin-off", "spinoff")
    cleaned = cleaned.replace("green-lit", "")
    words: list[str] = []
    for token in re.findall(r"[^\W_]+", cleaned):
        token = re.sub(r"^(\d+)(st|nd|rd|th)$", r"\1", token)
        token = _NUMBERS.get(token, token)
        token = _SYNONYMS.get(token, token)
        if token not in _STOP_WORDS and token not in _IGNORED:
            words.append(token)
    return tuple(words)


def _signature(headline: str) -> _Signature:
    text = _plain(headline)
    words = _words(text)
    boundary = _SUBJECT_END.search(text)
    subject = frozenset(_words(text[: boundary.start()])) if boundary else frozenset()

    seasons: set[str] = set()
    for match in re.finditer(r"\bseason\s+(\d+|first|second|third|fourth|fifth)\b", text):
        seasons.add(_NUMBERS.get(match[1], match[1]))
    for match in re.finditer(
        r"\b(\d+(?:st|nd|rd|th)?|first|second|third|fourth|fifth)\s+season\b", text
    ):
        value = re.sub(r"(st|nd|rd|th)$", "", match[1]) if match[1][0].isdigit() else match[1]
        seasons.add(_NUMBERS.get(value, value))
    if re.search(r"\bfinal season\b", text):
        seasons.add("final")

    lead_match = re.match(
        r"""\s*['"]?([\w-]+)(?:\s+(?:tv\s+)?(?:anime|manga|season)|\s+[—–‒:-])""",
        text,
    )
    installments = tuple(
        frozenset(re.findall(r"\b" + label + r"\s+(\w+)", text))
        for label in ("episode", "part", "volume", "chapter")
    )
    announcement = None
    if re.search(r"\b(?:gets|getting|announced|announces)\b", text):
        if re.search(r"\b(?:film|movie)\b", text):
            announcement = "film"
        elif re.search(r"\banime\b", text):
            announcement = "anime"

    return _Signature(
        words=words,
        tokens=frozenset(words),
        lead=lead_match[1] if lead_match else None,
        seasons=frozenset(seasons),
        installments=installments,
        subject=subject,
        announcement=announcement,
    )


def _same_subject(a: _Signature, b: _Signature) -> bool:
    x, y = a.words, b.words
    if len(x) > 1 and len(y) > 1 and x[:2] == y[:2]:
        return True
    if a.lead and a.lead in y[:3] and (b.lead == a.lead or y[0] == a.lead):
        return True
    return bool(b.lead and b.lead in x[:3] and (a.lead == b.lead or x[0] == b.lead))


def _similar(a: _Signature, b: _Signature) -> bool:
    if not _same_subject(a, b):
        return False
    common = a.tokens & b.tokens
    if len(common) < 2:
        return False
    # Sharing only the work's title does not mean two headlines report the same event.
    subjects = [signature.subject for signature in (a, b) if signature.subject]
    subject = set(min(subjects, key=len)) if subjects else set(a.words[:2])
    a_event = a.tokens - subject - {"season"}
    b_event = b.tokens - subject - {"season"}
    shared_event = a_event & b_event
    if not a_event and not b_event:
        # Both headlines simply announce an adaptation of the same work.
        if a.announcement is None or a.announcement != b.announcement:
            return False
    elif not shared_event or len(shared_event) / min(len(a_event), len(b_event)) < 0.4:
        return False
    season_words = a.seasons | b.seasons | {"temporada"}
    a_details = a_event - season_words
    b_details = b_event - season_words
    if a_details and b_details and not a_details & b_details:
        # A shared season alone does not make two different events the same story.
        separate_events = {
            "trailer",
            "exhibition",
            "delayed",
            "delays",
            "cancelled",
            "canceled",
            "game",
            "song",
            "opening",
            "ending",
        }
        if not (a.seasons & b.seasons) or (a_details | b_details) & separate_events:
            return False
    if bool(a_details) != bool(b_details):
        details = a_details or b_details
        if details & {"trailer", "exhibition", "delayed", "delays", "cancelled", "canceled"}:
            return False
    if a.seasons and b.seasons and not a.seasons & b.seasons:
        return False
    if a.installments != b.installments:
        return False
    if ("review" in a.tokens) != ("review" in b.tokens):
        return False
    # Lists and numbered updates can share almost every word while covering different items.
    if a.words[0] == "top" or b.words[0] == "top":
        return a.tokens == b.tokens
    a_numbers = {word for word in a.tokens if word.isdigit()}
    b_numbers = {word for word in b.tokens if word.isdigit()}
    if a_numbers != b_numbers and a.tokens - a_numbers == b.tokens - b_numbers:
        return False
    dice = 2 * len(common) / (len(a.tokens) + len(b.tokens))
    overlap = len(common) / min(len(a.tokens), len(b.tokens))
    return dice >= 0.45 or (overlap >= 0.65 and len(common) >= 3)


class NewsIdentity(Protocol):
    @property
    def url(self) -> str: ...

    @property
    def headline(self) -> str: ...

    @property
    def published_at(self) -> datetime: ...


class NewsDeduplicator:
    def __init__(self, items: Iterable[NewsIdentity] = ()) -> None:
        self._urls: set[str] = set()
        self._headlines: dict[str, list[datetime]] = {}
        self._index: dict[str, list[tuple[_Signature, datetime]]] = {}
        for item in items:
            self.add(item)

    def contains(self, item: NewsIdentity) -> bool:
        if canonical_news_url(item.url) in self._urls:
            return True
        headline = normalized_news_headline(item.headline)
        if not headline:
            return False
        if any(
            abs(item.published_at - published) <= DUPLICATE_HEADLINE_WINDOW
            for published in self._headlines.get(headline, ())
        ):
            return True
        signature = _signature(item.headline)
        for key in _index_keys(signature):
            for other, published in self._index.get(key, ()):
                if abs(item.published_at - published) <= DUPLICATE_HEADLINE_WINDOW and _similar(
                    signature, other
                ):
                    return True
        return False

    def add(self, item: NewsIdentity) -> None:
        self._urls.add(canonical_news_url(item.url))
        headline = normalized_news_headline(item.headline)
        if headline:
            self._headlines.setdefault(headline, []).append(item.published_at)
            signature = _signature(item.headline)
            for key in _index_keys(signature):
                self._index.setdefault(key, []).append((signature, item.published_at))


def _index_keys(signature: _Signature) -> set[str]:
    # Every subject match shares one of these leading words.
    keys = set(signature.words[:3])
    if signature.lead:
        keys.add(signature.lead)
    return keys

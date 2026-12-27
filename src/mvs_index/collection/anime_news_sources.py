"""Attribution and reuse permissions for anime news publishers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit


class SummaryPermission(StrEnum):
    ALLOWED = "allowed"
    CONDITIONAL = "conditional"
    NOT_PERMITTED = "not_permitted"


@dataclass(frozen=True)
class AnimeNewsSource:
    key: str
    name: str
    homepage: str
    hosts: frozenset[str]
    language: str
    terms_url: str
    summary_permission: SummaryPermission
    summary_conditions: str
    license_name: str | None = None
    license_url: str | None = None

    def permission_for(self, url: str) -> SummaryPermission:
        if self.key == "ann":
            try:
                path = urlsplit(url).path
            except ValueError:
                return SummaryPermission.NOT_PERMITTED
            if not path.startswith("/news/"):
                return SummaryPermission.NOT_PERMITTED
        return self.summary_permission

    def attribution(self) -> dict[str, object]:
        return {
            "name": self.name,
            "url": self.homepage,
            "language": self.language,
            "license": self.license_name,
            "license_url": self.license_url,
        }


CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/"

ANN = AnimeNewsSource(
    key="ann",
    name="Anime News Network",
    homepage="https://www.animenewsnetwork.com/",
    hosts=frozenset({"animenewsnetwork.com", "www.animenewsnetwork.com"}),
    language="en",
    terms_url="https://www.animenewsnetwork.com/copyright-policy",
    summary_permission=SummaryPermission.CONDITIONAL,
    summary_conditions=(
        "News articles only. Rewrite in original words, credit and link to Anime News Network, "
        "use other sources so that Anime News Network is not the majority, and include original "
        "content."
    ),
)

YOMIMONO = AnimeNewsSource(
    key="yomimono",
    name="Yomimono",
    homepage="https://yomimono.id/",
    hosts=frozenset({"yomimono.id", "www.yomimono.id"}),
    language="en",
    terms_url="https://yomimono.id/about",
    summary_permission=SummaryPermission.ALLOWED,
    summary_conditions=(
        "Story text only, under CC BY 4.0. Credit and link to Yomimono and its license, and "
        "indicate changes. Images and quotations from other outlets are excluded."
    ),
    license_name="CC BY 4.0",
    license_url=CC_BY_URL,
)

ANIME_NEWSWIRE = AnimeNewsSource(
    key="animenewswire",
    name="Anime Newswire",
    homepage="https://animenewswire.com/",
    hosts=frozenset({"animenewswire.com", "www.animenewswire.com"}),
    language="en",
    terms_url="https://animenewswire.com/terms-and-conditions/",
    summary_permission=SummaryPermission.NOT_PERMITTED,
    summary_conditions=(
        "The publisher allows attributed links and short quotations. "
        "It does not grant permission to generate summaries."
    ),
)

COSMONAUTA_GEEK = AnimeNewsSource(
    key="cosmonautageek",
    name="Cosmonauta Geek",
    homepage="https://cosmonautageek.com/",
    hosts=frozenset({"cosmonautageek.com", "www.cosmonautageek.com"}),
    language="pt-BR",
    terms_url="https://cosmonautageek.com/api/",
    summary_permission=SummaryPermission.CONDITIONAL,
    summary_conditions=(
        "Only text supplied by the CC BY 4.0 open-data news feed. Credit and link to "
        "Cosmonauta Geek and its license, and indicate changes. Images are excluded."
    ),
    license_name="CC BY 4.0",
    license_url=CC_BY_URL,
)

ANIME_NEWS_SOURCES = (ANN, YOMIMONO, ANIME_NEWSWIRE, COSMONAUTA_GEEK)
_BY_NAME = {source.name: source for source in ANIME_NEWS_SOURCES}


def anime_news_source(name: str) -> AnimeNewsSource | None:
    return _BY_NAME.get(name)


def summary_permission(source_name: str, url: str) -> SummaryPermission:
    """Unknown publishers are not permitted to be summarized."""
    source = anime_news_source(source_name)
    if source is None:
        return SummaryPermission.NOT_PERMITTED
    return source.permission_for(url)


def anime_news_metadata(source_name: str, url: str) -> dict[str, object]:
    source = anime_news_source(source_name)
    return {
        "attribution": source.attribution()
        if source
        else {
            "name": source_name,
            "url": None,
            "language": None,
            "license": None,
            "license_url": None,
        },
        "summary_permission": summary_permission(source_name, url).value,
    }

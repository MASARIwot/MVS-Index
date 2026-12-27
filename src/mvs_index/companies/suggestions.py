"""Suggest ticker mappings from names. Suggestions never write mappings."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from mvs_index.companies.anilist_studios import StoredAniListStudio

# Local hints for admin review only. AniList does not provide ownership data.
RELATED_COMPANY_NAMES: dict[str, tuple[str, ...]] = {
    "sony": (
        "Aniplex",
        "A-1 Pictures",
        "Crunchyroll",
        "Sony Pictures",
        "Sony Music",
        "Sony Music Entertainment",
    ),
    "bandai namco": (
        "Bandai",
        "Bandai Visual",
        "Namco",
        "Sunrise",
        "Lantis",
    ),
    "kadokawa": (
        "ASCII Media Works",
        "Enterbrain",
        "Media Factory",
        "Dengeki",
        "Kadokawa Shoten",
        "ENGI",
    ),
    "toei animation": ("Toei", "Toei Company"),
    "disney": ("Pixar", "Marvel", "Lucasfilm", "20th Century Fox", "20th Century Studios"),
    "square enix": ("Taito",),
}

_CORPORATE_SUFFIXES = frozenset(
    {
        "group",
        "holdings",
        "corporation",
        "corp",
        "inc",
        "co",
        "ltd",
        "limited",
        "company",
    }
)


class TrackedCompany(Protocol):
    @property
    def symbol(self) -> str: ...

    @property
    def name_en(self) -> str: ...

    @property
    def name_uk(self) -> str: ...


@dataclass(frozen=True)
class MappingSuggestion:
    anilist_studio_id: int
    studio_name: str
    symbol: str
    company_name: str
    reason: str
    title_count: int


def normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", normalized).split())


def _company_name(value: str) -> str:
    words = normalize_name(value).split()
    while words and words[0] == "the":
        words.pop(0)
    while len(words) > 1 and words[-1] in _CORPORATE_SUFFIXES:
        words.pop()
    if len(words) > 1 and words[:2] == ["walt", "disney"]:
        words.pop(0)
    return " ".join(words)


def _contains(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


class MappingSuggester:
    def __init__(self, related_names: dict[str, tuple[str, ...]] | None = None) -> None:
        self._related_names = RELATED_COMPANY_NAMES if related_names is None else related_names

    def suggest(
        self,
        studios: Iterable[StoredAniListStudio],
        companies: Sequence[TrackedCompany],
        confirmed: set[tuple[int, str]] | None = None,
    ) -> list[MappingSuggestion]:
        confirmed = confirmed or set()
        result: list[MappingSuggestion] = []
        for studio in studios:
            for company in companies:
                if (studio.anilist_id, company.symbol) in confirmed:
                    continue
                reason = self._reason(studio.name, company)
                if reason is not None:
                    result.append(
                        MappingSuggestion(
                            anilist_studio_id=studio.anilist_id,
                            studio_name=studio.name,
                            symbol=company.symbol,
                            company_name=company.name_en,
                            reason=reason,
                            title_count=len(studio.titles),
                        )
                    )
        order = {"exact": 0, "similar": 1, "related": 2}
        return sorted(
            result,
            key=lambda item: (
                order[item.reason],
                -item.title_count,
                item.studio_name.casefold(),
                item.anilist_studio_id,
                item.symbol,
            ),
        )

    def _reason(self, studio_name: str, company: TrackedCompany) -> str | None:
        studio = _company_name(studio_name)
        if not studio:
            return None
        names = [
            name
            for name in dict.fromkeys(
                (_company_name(company.name_en), _company_name(company.name_uk))
            )
            if name
        ]
        if studio in names:
            return "exact"
        for name in names:
            if len(name.replace(" ", "")) >= 3 and _contains(studio, name):
                return "similar"
        for name in names:
            for alias in self._related_names.get(name, ()):
                if _contains(studio, normalize_name(alias)):
                    return "related"
        return None

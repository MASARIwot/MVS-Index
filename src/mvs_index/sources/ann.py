"""Anime News Network Encyclopedia metadata."""

from __future__ import annotations

import re
from xml.etree import ElementTree

from mvs_index.collection.anilist_details import short_description
from mvs_index.collection.errors import ProviderError
from mvs_index.sources.base import FetchContext, SourceProvider, SourceResult
from mvs_index.sources.domain import (
    Metadata,
    TrackedTitle,
    integer,
    number,
    numeric_id,
    parse_xml,
    published_date,
    source_url,
    text,
    unique,
)
from mvs_index.sources.http import SourceHttpClient

ANN_URL = "https://cdn.animenewsnetwork.com/encyclopedia/api.xml"

_DATE = r"\d{4}(?:-\d{2}(?:-\d{2})?)?"
_FORMATS = {
    "TV": "TV",
    "movie": "MOVIE",
    "MOVIE": "MOVIE",
    "OVA": "OVA",
    "ONA": "ONA",
    "web": "ONA",
    "special": "SPECIAL",
    "TV special": "SPECIAL",
    "music video": "MUSIC",
}
_GENRES = {
    "action": "Action",
    "adventure": "Adventure",
    "comedy": "Comedy",
    "drama": "Drama",
    "fantasy": "Fantasy",
    "horror": "Horror",
    "music": "Music",
    "mystery": "Mystery",
    "romance": "Romance",
    "science fiction": "Sci-Fi",
    "sci-fi": "Sci-Fi",
    "sports": "Sports",
    "thriller": "Thriller",
}
_STUDIO_ROLES = frozenset({"animation production", "animation studio"})


class AnnEncyclopediaProvider(SourceProvider):
    name = "ann"
    identifier = "ann"
    batch_size = 20
    stores_metadata = True

    def __init__(self, http: SourceHttpClient) -> None:
        self._http = http

    async def fetch(
        self, titles: list[TrackedTitle], context: FetchContext
    ) -> dict[int, SourceResult]:
        ids = unique([title.identifier("ann") for title in titles])
        if not ids:
            return {}
        parsed = await self._fetch_ids(ids)
        return {
            title.id: SourceResult(metadata=parsed.get(title.identifier("ann") or ""))
            for title in titles
        }

    async def _fetch_ids(self, ids: list[str]) -> dict[str, Metadata]:
        data = await self._http.get(
            ANN_URL,
            params={"anime": "/".join(ids)},
            accept="application/xml",
            max_bytes=30_000_000,
        )
        root = parse_xml(data)
        if root.tag != "ann":
            raise ProviderError("ann: unusable response")
        parsed: dict[str, Metadata] = {}
        duplicates: set[str] = set()
        for anime in root.findall("anime"):
            identifier = numeric_id(anime.get("id"))
            if identifier is None or identifier not in ids:
                continue
            if identifier in parsed:
                duplicates.add(identifier)
            parsed[identifier] = self.parse(anime, identifier)
        for identifier in duplicates:
            parsed.pop(identifier, None)

        # ANN can return an incomplete batch. Request omitted entries in smaller batches.
        missing = [identifier for identifier in ids if identifier not in parsed]
        missing = [identifier for identifier in missing if identifier not in duplicates]
        if missing and len(ids) > 1:
            middle = (len(missing) + 1) // 2
            if len(missing) == 1:
                parsed.update(await self._fetch_ids(missing))
            else:
                parsed.update(await self._fetch_ids(missing[:middle]))
                parsed.update(await self._fetch_ids(missing[middle:]))
        return parsed

    @staticmethod
    def parse(anime: ElementTree.Element, identifier: str) -> Metadata:
        metadata = Metadata(identifier, source_url("ann", identifier) or "")
        info: dict[str, list[ElementTree.Element]] = {}
        for item in anime.findall("info"):
            info.setdefault(item.get("type", ""), []).append(item)

        def values(kind: str, language: str | None = None) -> list[str]:
            result: list[str] = []
            for item in info.get(kind, []):
                if language is not None and (item.get("lang") or "").upper() != language:
                    continue
                value = text("".join(item.itertext()), 2000)
                if value:
                    result.append(value)
            return unique(result)

        main = values("Main title")
        english = values("Main title", "EN")
        metadata.put("title", (english or main or [text(anime.get("name"))])[0])
        metadata.put(
            "title_uk",
            next(iter(values("Main title", "UK") + values("Alternative title", "UK")), None),
        )
        japanese = values("Main title", "JA") + values("Alternative title", "JA")
        native = [value for value in japanese if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", value)]
        metadata.put("title_native", next(iter(native), None))
        alternatives = values("Alternative title", "EN") + values("Main title")
        metadata.put(
            "alternative_titles",
            [value for value in unique(alternatives) if value != metadata.fields.get("title")][:10],
        )

        genres = [
            _GENRES.get(genre.casefold(), genre[:1].upper() + genre[1:])
            for genre in values("Genres")
        ]
        metadata.put("genres", unique(genres))
        metadata.put("description", short_description(next(iter(values("Plot Summary")), None)))
        metadata.put("format", _FORMATS.get(anime.get("type", "")))
        metadata.put(
            "episodes",
            integer(next(iter(values("Number of episodes")), None), 1),
        )

        starts: list[str] = []
        ends: list[str] = []
        for vintage in values("Vintage"):
            # Parenthesized dates describe regional releases and are not original dates.
            match = re.fullmatch(
                rf"({_DATE})(?:\s+to\s+({_DATE}|\?))?",
                vintage,
            )
            if not match:
                continue
            start = published_date(match.group(1))
            end = published_date(match.group(2)) if match.group(2) else None
            if start:
                starts.append(start)
            if end:
                ends.append(end)

        premieres: list[str] = []
        for premiere in values("Premiere date"):
            match = re.fullmatch(rf"({_DATE})(?:\s*\(Japan\))?", premiere)
            if match and (date_value := published_date(match.group(1))):
                premieres.append(date_value)

        start_dates = unique(starts)
        premiere_dates = unique(premieres)
        start_date = start_dates[0] if len(start_dates) == 1 else None
        if len(premiere_dates) == 1:
            premiere_date = premiere_dates[0]
            if start_date is None or premiere_date.startswith(start_date):
                start_date = premiere_date
        metadata.put("start_date", start_date)
        end_dates = unique(ends)
        if len(end_dates) == 1:
            metadata.put("end_date", end_dates[0])

        companies: list[dict[str, str]] = []
        studios: list[dict[str, str]] = []
        for credit in anime.findall("credit"):
            role = text(credit.findtext("task"), 200)
            if not role:
                continue
            for company in credit.findall("company"):
                name = text("".join(company.itertext()), 300)
                if not name:
                    continue
                entry = {"name": name, "role": role}
                if entry not in companies:
                    companies.append(entry)
                if role.casefold() in _STUDIO_ROLES and {"name": name} not in studios:
                    studios.append({"name": name})
        metadata.put("companies", companies)
        metadata.put("studios", studios)

        ratings = anime.find("ratings")
        if ratings is not None:
            votes = integer(ratings.get("nb_votes"), 1)
            score = number(ratings.get("weighted_score"), 0, 10)
            if votes is not None and score is not None:
                metadata.put(
                    "score", {"value": round(float(score), 2), "scale": 10, "votes": votes}
                )
        return metadata

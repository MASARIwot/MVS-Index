"""Persist and read Japanese source records and their review state."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import Title, TitleDetails
from mvs_index.db.source_models import JapaneseSourceRecord, TitleSourceRecord
from mvs_index.sources.base import SourceResult
from mvs_index.sources.domain import SOURCE_NAMES, TrackedTitle, as_dict, utc
from mvs_index.sources.japanese_domain import distinct

LICENSES = {
    "madb": {
        "attribution": "出典：独立行政法人国立美術館国立アートリサーチセンター メディア芸術データベース",
        "license": "Media Arts Database terms",
        "license_url": "https://mediaarts-db.artmuseums.go.jp/user_terms",
    },
    "jawikipedia": {
        "attribution": "日本語版ウィキペディアの執筆者",
        "license": "CC BY-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
    },
}


async def load_matching_context(
    session: AsyncSession, titles: list[TrackedTitle]
) -> list[TrackedTitle]:
    if not titles:
        return []
    ids = [title.id for title in titles]
    details = {
        row.title_id: row
        for row in (
            await session.execute(select(TitleDetails).where(TitleDetails.title_id.in_(ids)))
        ).scalars()
    }
    aliases: dict[int, list[str]] = {title.id: [] for title in titles}
    by_id = {title.id: title for title in titles}
    records = (
        await session.execute(
            select(TitleSourceRecord)
            .where(
                TitleSourceRecord.title_id.in_(ids),
                TitleSourceRecord.source.in_(("wikidata", "ann")),
            )
            .order_by(TitleSourceRecord.title_id, TitleSourceRecord.source)
        )
    ).scalars()
    for record in records:
        title = by_id[record.title_id]
        if record.anchor == title.anchor and title.identifier(record.source) == record.external_id:
            native = as_dict(as_dict(record.fields).get("title_native")).get("value")
            if isinstance(native, str) and native.strip():
                aliases[title.id].append(native.strip())

    result: list[TrackedTitle] = []
    for title in titles:
        detail = details.get(title.id)
        valid = (
            detail is not None
            and title.anilist_id is not None
            and str(detail.anilist_id) == title.anilist_id
        )
        result.append(
            replace(
                title,
                format=detail.format if valid and detail is not None else None,
                year=detail.season_year if valid and detail is not None else None,
                aliases=tuple(distinct(aliases[title.id])),
            )
        )
    return result


def serialize(row: JapaneseSourceRecord) -> dict[str, Any]:
    return {
        "source": row.source,
        "name": SOURCE_NAMES.get(row.source, row.source),
        "external_id": row.external_id,
        "url": row.url,
        "status": row.status,
        "reason": row.reason,
        "titles": row.titles,
        "creators": row.creators,
        "publishers": row.publishers,
        "description": row.description,
        "original": row.original,
        "collected_at": utc(row.collected_at).isoformat(),
        "modified": True,
        **LICENSES.get(row.source, {}),
    }


class JapaneseSourceStorage:
    async def save(
        self,
        session: AsyncSession,
        source: str,
        title: Title,
        result: SourceResult,
        now: datetime,
    ) -> bool:
        match = result.japanese
        if match is None:
            return False
        # Serialize reconciliation so concurrent batches cannot publish conflicting mappings.
        await session.execute(text("SELECT pg_advisory_xact_lock(180018)"))
        previous = list(
            (
                await session.execute(
                    select(JapaneseSourceRecord).where(
                        JapaneseSourceRecord.source == source,
                        JapaneseSourceRecord.lookup_title_id == title.id,
                    )
                )
            ).scalars()
        )
        if (
            result.partial
            and match.status != "matched"
            and any(row.status == "matched" and row.anchor == title.external_id for row in previous)
        ):
            return True

        await session.execute(
            delete(JapaneseSourceRecord).where(
                JapaneseSourceRecord.source == source,
                JapaneseSourceRecord.lookup_title_id == title.id,
            )
        )
        common: dict[str, Any] = {
            "source": source,
            "lookup_title_id": title.id,
            "anchor": title.external_id,
            "collected_at": now,
        }
        if not match.records:
            session.add(
                JapaneseSourceRecord(
                    **common,
                    status=match.status,
                    reason=match.reason,
                    titles=[],
                    creators=[],
                    publishers=[],
                    original={},
                )
            )
        for record in match.records:
            session.add(
                JapaneseSourceRecord(
                    **common,
                    title_id=title.id if match.status == "matched" else None,
                    external_id=record.external_id,
                    status=match.status,
                    reason=match.reason,
                    url=record.url,
                    titles=record.titles,
                    creators=record.creators,
                    publishers=record.publishers,
                    description=record.description,
                    original=record.original,
                )
            )
        await session.flush()

        if match.status == "matched" and match.records:
            external_id = match.records[0].external_id
            conflicts = list(
                (
                    await session.execute(
                        select(JapaneseSourceRecord, Title)
                        .join(Title, Title.id == JapaneseSourceRecord.lookup_title_id)
                        .where(
                            JapaneseSourceRecord.source == source,
                            JapaneseSourceRecord.external_id == external_id,
                            or_(
                                JapaneseSourceRecord.status == "matched",
                                (
                                    (JapaneseSourceRecord.status == "ambiguous")
                                    & (JapaneseSourceRecord.reason == "shared_record")
                                ),
                            ),
                        )
                    )
                ).all()
            )
            current = [
                row
                for row, owner in conflicts
                if owner.kind == "anime" and row.anchor == owner.external_id
            ]
            if len({row.lookup_title_id for row in current}) > 1:
                for row in current:
                    row.status = "ambiguous"
                    row.title_id = None
                    row.reason = "shared_record"
                await session.flush()
        return match.status == "matched"

    async def for_title(self, session: AsyncSession, title: Title) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                select(JapaneseSourceRecord)
                .where(
                    JapaneseSourceRecord.title_id == title.id,
                    JapaneseSourceRecord.status == "matched",
                )
                .order_by(JapaneseSourceRecord.source.desc(), JapaneseSourceRecord.id)
            )
        ).scalars()
        return [
            serialize(row)
            for row in rows
            if title.kind == "anime" and row.anchor == title.external_id
        ]

    async def unresolved(
        self, session: AsyncSession, titles: list[TrackedTitle]
    ) -> dict[int, list[dict[str, Any]]]:
        by_id = {title.id: title for title in titles}
        rows = (
            await session.execute(
                select(JapaneseSourceRecord)
                .where(JapaneseSourceRecord.status.in_(("unmatched", "ambiguous")))
                .order_by(JapaneseSourceRecord.lookup_title_id, JapaneseSourceRecord.id)
            )
        ).scalars()
        grouped: dict[tuple[int, str], dict[str, Any]] = {}
        for row in rows:
            title = by_id.get(row.lookup_title_id)
            if title is None or row.anchor != title.anchor:
                continue
            entry = grouped.setdefault(
                (title.id, row.source),
                {
                    "provider": row.source,
                    "status": row.status,
                    "reason": row.reason,
                    "candidates": [],
                    "records": [],
                },
            )
            if row.external_id:
                entry["candidates"].append(row.external_id)
                entry["records"].append(
                    {
                        "id": row.external_id,
                        "title": next(iter(row.titles), row.external_id),
                        "url": row.url,
                    }
                )
        result: dict[int, list[dict[str, Any]]] = {}
        for (title_id, _), entry in grouped.items():
            result.setdefault(title_id, []).append(entry)
        return result


PARTIAL_RETRY = timedelta(days=1)

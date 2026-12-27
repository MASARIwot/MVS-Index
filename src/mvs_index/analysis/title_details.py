"""Read stored descriptive metadata and resolve links to stored titles."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.collection.anilist_details import anilist_id
from mvs_index.db.models import Title, TitleDetails


class TitleDetailsReader:
    async def read(self, session: AsyncSession, title: Title) -> dict[str, object]:
        if title.kind != "anime":
            return {}
        details = await session.get(TitleDetails, title.id)
        if details is None or details.anilist_id != anilist_id(title.external_id):
            return {}

        result: dict[str, object] = {}
        for field in (
            "description",
            "average_score",
            "genres",
            "studios",
            "other_studios",
            "format",
            "season",
            "season_year",
            "status",
            "episodes",
        ):
            value = getattr(details, field)
            if value is not None and value != "" and value != []:
                result[field] = value

        relations = [
            relation
            for relation in details.relations
            if relation.get("type") in ("PREQUEL", "SEQUEL")
            and relation.get("name")
            and isinstance(relation.get("anilist_id"), int)
        ]
        if relations:
            external_ids = [str(relation["anilist_id"]) for relation in relations]
            rows = (
                await session.execute(
                    select(Title).where(
                        Title.kind == "anime",
                        Title.external_id.in_(external_ids),
                        Title.id != title.id,
                    )
                )
            ).scalars()
            stored = {row.external_id: row for row in rows}
            output: list[dict[str, object]] = []
            for relation in relations:
                item: dict[str, object] = {
                    "type": relation["type"],
                    "anilist_id": relation["anilist_id"],
                    "name": relation["name"],
                }
                local = stored.get(str(relation["anilist_id"]))
                if local is not None:
                    item["title_id"] = local.id
                    item["name"] = local.name_uk.strip() or local.name_en
                output.append(item)
            result["relations"] = output
        return result

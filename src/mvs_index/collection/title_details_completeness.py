"""Determine whether stored title details contain every field the collector stores."""

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from mvs_index.collection.anilist_details import STORED_DETAIL_FIELDS


class TitleDetailsCompleteness:
    def __init__(self, required_fields: Iterable[str] = STORED_DETAIL_FIELDS) -> None:
        self.required_fields = tuple(required_fields)

    def is_incomplete(self, collected_at: datetime | None, collected_fields: Any) -> bool:
        """Check recorded fields; empty and null values are valid collected data."""
        if collected_at is None:
            # Titles never collected successfully follow their existing initial schedule.
            return False
        if not isinstance(collected_fields, list):
            return True
        recorded = {field for field in collected_fields if isinstance(field, str)}
        return not recorded.issuperset(self.required_fields)

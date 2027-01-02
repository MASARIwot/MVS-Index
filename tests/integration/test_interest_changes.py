from datetime import UTC, datetime

import pytest
from sqlalchemy import delete

from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import ServiceStatus

pytestmark = pytest.mark.integration


async def test_history_reports_partial_collection_days(api_client) -> None:
    factory = get_session_factory()
    names = ["anilist_partial:2026-12-26", "anilist_partial:invalid"]
    async with factory() as session:
        await session.execute(delete(ServiceStatus).where(ServiceStatus.name.in_(names)))
        for name in names:
            session.add(
                ServiceStatus(
                    name=name,
                    last_seen_at=datetime(2026, 12, 26, 12, tzinfo=UTC),
                    detail="partial",
                )
            )
        await session.commit()
    try:
        response = await api_client.get("/api/v1/mentions/history", params={"to": "2026-12-26"})
        assert response.status_code == 200
        assert "2026-12-26" in response.json()["partial_days"]
        assert "invalid" not in response.json()["partial_days"]
    finally:
        async with factory() as session:
            await session.execute(delete(ServiceStatus).where(ServiceStatus.name.in_(names)))
            await session.commit()

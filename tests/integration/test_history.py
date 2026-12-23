from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import get_session_factory
from mvs_index.db.models import (
    DailyPrice,
    IndexConstituent,
    IndexValue,
    IndexVersion,
    Ticker,
)

pytestmark = pytest.mark.integration

PRICE_DAYS = [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)]


async def _reset(session) -> None:
    await session.execute(delete(IndexValue))
    await session.execute(delete(IndexConstituent))
    await session.execute(delete(IndexVersion))
    await session.execute(delete(DailyPrice))
    await session.commit()


@pytest.mark.asyncio
async def test_price_history_returns_stored_closes_in_date_order(
    api_client: AsyncClient,
    settings,
) -> None:
    from mvs_index.db.engine import init_engine

    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await seed_collection_defaults(session)
        await _reset(session)
        ticker = await session.scalar(select(Ticker).where(Ticker.symbol == "NFLX"))
        assert ticker is not None
        close = Decimal("100")
        for day in PRICE_DAYS:
            session.add(
                DailyPrice(
                    ticker_id=ticker.id,
                    session_date=day,
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=Decimal("1000"),
                    stale=day == PRICE_DAYS[-1],
                )
            )
            close += Decimal("2")
        await session.commit()

    missing = await api_client.get("/api/v1/prices/history")
    unknown = await api_client.get("/api/v1/prices/history", params={"symbol": "NOPE"})
    response = await api_client.get("/api/v1/prices/history", params={"symbol": "NFLX"})
    empty = await api_client.get("/api/v1/prices/history", params={"symbol": "DIS"})

    assert missing.status_code == 422
    assert unknown.status_code == 404
    assert response.status_code == 200
    payload = response.json()
    assert payload["symbol"] == "NFLX"
    assert payload["currency"] == "USD"
    assert [item["session_date"] for item in payload["items"]] == [
        "2026-12-16",
        "2026-12-17",
        "2026-12-18",
    ]
    assert [Decimal(item["close"]) for item in payload["items"]] == [
        Decimal("100"),
        Decimal("102"),
        Decimal("104"),
    ]
    assert payload["items"][-1]["stale"] is True
    assert empty.status_code == 200
    assert empty.json()["items"] == []


@pytest.mark.asyncio
async def test_index_history_returns_stored_values_without_computing(
    api_client: AsyncClient,
    settings,
) -> None:
    from mvs_index.db.engine import init_engine

    init_engine(settings)
    factory = get_session_factory()
    async with factory() as session:
        await seed_collection_defaults(session)
        await _reset(session)
        ticker = await session.scalar(select(Ticker).where(Ticker.symbol == "NFLX"))
        assert ticker is not None
        version = IndexVersion(
            valid_from=date(2026, 12, 16),
            base_currency="USD",
            start_date=date(2026, 12, 16),
            base_value=Decimal("100"),
        )
        session.add(version)
        await session.flush()
        session.add(
            IndexConstituent(version_id=version.id, ticker_id=ticker.id, weight=Decimal("1"))
        )
        session.add(
            IndexValue(
                version_id=version.id,
                session_date=date(2026, 12, 16),
                value=Decimal("100"),
                stale=False,
            )
        )
        session.add(
            IndexValue(
                version_id=version.id,
                session_date=date(2026, 12, 18),
                value=Decimal("104.5"),
                stale=True,
            )
        )
        await session.commit()

    empty_before = await api_client.get("/api/v1/index/history")
    assert empty_before.status_code == 200
    payload = empty_before.json()
    assert payload["currency"] == "USD"
    assert Decimal(payload["base_value"]) == Decimal("100")
    assert payload["start_date"] == "2026-12-16"
    assert [item["session_date"] for item in payload["items"]] == ["2026-12-16", "2026-12-18"]
    assert [Decimal(item["value"]) for item in payload["items"]] == [
        Decimal("100"),
        Decimal("104.5"),
    ]
    assert payload["items"][1]["stale"] is True

    async with factory() as session:
        await _reset(session)

    empty = await api_client.get("/api/v1/index/history")
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["currency"] is None

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, select
from tests.unit.fakes import FakeFxProvider, FakePriceProvider, bar, fx

from mvs_index.analysis.quotes import latest_fx_payload, latest_price_payloads
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.fx import FxCollector
from mvs_index.collection.prices import PriceCollector
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import DailyPrice, FxRate, Ticker
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_collectors_store_session_dates_and_dated_fx(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    clock = FrozenClock(datetime(2026, 12, 22, 8, 0, tzinfo=UTC))
    prices = FakePriceProvider(
        "yahoo",
        {
            "7974.T": [bar(date(2026, 12, 21), "8000"), bar(date(2026, 12, 22), "8100")],
            "NFLX": [bar(date(2026, 12, 21), "92.5"), bar(date(2026, 12, 22), "93.25")],
        },
    )
    usd_jpy = FakeFxProvider(
        "ecb",
        [fx("JPY", date(2026, 12, 21), "161.62", "ecb"), fx("JPY", date(2026, 12, 22), "161.68", "ecb")],
    )
    usd_uah = FakeFxProvider("nbu", [fx("UAH", date(2026, 12, 21), "45.2247", "nbu")])

    async with factory() as session:
        await session.execute(delete(DailyPrice))
        await session.execute(delete(FxRate))
        await session.commit()
        await seed_collection_defaults(session)
        await PriceCollector(prices, clock, backfill_days=10).collect(session)
        await FxCollector(usd_jpy, usd_uah, clock, backfill_days=10).collect(session)

        nintendo = (
            await session.execute(select(Ticker).where(Ticker.symbol == "7974.T"))
        ).scalar_one()
        netflix = (await session.execute(select(Ticker).where(Ticker.symbol == "NFLX"))).scalar_one()
        nintendo_dates = (
            await session.execute(
                select(DailyPrice.session_date)
                .where(DailyPrice.ticker_id == nintendo.id)
                .order_by(DailyPrice.session_date)
            )
        ).scalars().all()
        netflix_dates = (
            await session.execute(
                select(DailyPrice.session_date)
                .where(DailyPrice.ticker_id == netflix.id)
                .order_by(DailyPrice.session_date)
            )
        ).scalars().all()
        fx_payload = await latest_fx_payload(session, date(2026, 12, 22))
        price_payload = await latest_price_payloads(session)

    await dispose_engine()

    assert nintendo_dates[-1] == date(2026, 12, 22)
    assert netflix_dates[-1] == date(2026, 12, 21)
    assert date(2026, 12, 22) not in netflix_dates
    assert Decimal(str(fx_payload["usd_jpy"]["rate"])) == Decimal("161.68")
    assert fx_payload["usd_jpy"]["rate_date"] == "2026-12-22"
    assert Decimal(str(fx_payload["usd_uah"]["rate"])) == Decimal("45.2247")
    assert fx_payload["usd_uah"]["rate_date"] == "2026-12-21"
    assert fx_payload["usd_uah"]["stale"] is True
    nintendo_quote = next(item for item in price_payload if item["symbol"] == "7974.T")
    assert nintendo_quote["session_date"] == "2026-12-22"
    assert Decimal(str(nintendo_quote["close"])) == Decimal("8100")
    converted = nintendo_quote["converted"]
    assert converted is not None
    assert converted["stale"] is True
    assert converted["rate_date"] == "2026-12-21"

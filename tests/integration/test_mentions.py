from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select
from tests.unit.fakes import FakeAniListProvider, FakeSteamProvider, anilist_media

from mvs_index.analysis.mentions import latest_mention_payloads
from mvs_index.collection.anilist import POPULARITY_SORT, TRENDING_SORT
from mvs_index.collection.clock import FrozenClock
from mvs_index.collection.mentions import AniListCollector, SteamCollector
from mvs_index.collection.seed import seed_collection_defaults
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import (
    CalendarEvent,
    MentionSnapshot,
    MentionTrend,
    Ticker,
    Title,
    TitleTicker,
)
from mvs_index.settings import Settings

pytestmark = pytest.mark.integration

ONE_PIECE = anilist_media(21, "One Piece", 184, 512340)
TITAN = anilist_media(16498, "Attack on Titan", 97, 801221)
DEATH_NOTE = anilist_media(1535, "Death Note", 41, 790002)
BEBOP = anilist_media(1, "Cowboy Bebop", 12, 320110)


async def _reset_mentions(session) -> None:
    await session.execute(delete(MentionTrend))
    await session.execute(delete(MentionSnapshot))
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(TitleTicker))
    await session.execute(delete(Title))
    await session.commit()


@pytest.mark.asyncio
async def test_anilist_collector_stores_today_and_does_not_backfill(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeAniListProvider(
        {
            TRENDING_SORT: [ONE_PIECE, TITAN],
            POPULARITY_SORT: [TITAN, DEATH_NOTE],
        },
        by_id={1: BEBOP},
    )
    first_day = FrozenClock(datetime(2026, 12, 22, 8, 0, tzinfo=UTC))
    later_day = FrozenClock(datetime(2026, 12, 24, 8, 0, tzinfo=UTC))

    async with factory() as session:
        await _reset_mentions(session)
        await seed_collection_defaults(session)
        first = await AniListCollector(provider, first_day).collect(session)
        second = await AniListCollector(provider, later_day).collect(session)
        dates = (
            await session.execute(
                select(MentionSnapshot.snapshot_date).distinct().order_by(MentionSnapshot.snapshot_date)
            )
        ).scalars().all()
        titles = (await session.execute(select(Title).order_by(Title.external_id))).scalars().all()
        mappings = await session.scalar(select(func.count()).select_from(TitleTicker))
        payload = await latest_mention_payloads(session)
        one_piece = next(title for title in titles if title.external_id == "21")
        trending = await session.scalar(
            select(MentionSnapshot.value).where(
                MentionSnapshot.title_id == one_piece.id,
                MentionSnapshot.snapshot_date == date(2026, 12, 22),
                MentionSnapshot.source == "anilist_trending",
            )
        )

    await dispose_engine()

    assert first == "anilist:6:failed:0"
    assert second == "anilist:6:failed:0"
    assert dates == [date(2026, 12, 22), date(2026, 12, 24)]
    assert date(2026, 12, 23) not in dates
    assert {title.external_id for title in titles} == {"21", "16498", "1535"}
    assert mappings == 0
    assert Decimal(str(trending)) == Decimal("184")
    assert {item["snapshot_date"] for item in payload} == {"2026-12-24"}
    assert provider.chart_calls.count(TRENDING_SORT) == 2
    assert provider.id_calls == []


@pytest.mark.asyncio
async def test_anilist_collector_refreshes_known_titles_off_the_chart(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeAniListProvider(
        {TRENDING_SORT: [ONE_PIECE], POPULARITY_SORT: [ONE_PIECE]},
        by_id={1: BEBOP},
    )
    clock = FrozenClock(datetime(2026, 12, 22, 8, 0, tzinfo=UTC))

    async with factory() as session:
        await _reset_mentions(session)
        session.add(
            Title(kind="anime", name_en="Cowboy Bebop", name_uk="Cowboy Bebop", external_id="1")
        )
        await session.commit()
        result = await AniListCollector(provider, clock).collect(session)
        sources = (
            await session.execute(
                select(Title.external_id, MentionSnapshot.source, MentionSnapshot.value)
                .join(MentionSnapshot, MentionSnapshot.title_id == Title.id)
                .order_by(Title.external_id, MentionSnapshot.source)
            )
        ).all()

    await dispose_engine()

    assert result == "anilist:4:failed:0"
    assert provider.id_calls == [[1]]
    assert {(row.external_id, row.source) for row in sources} == {
        ("1", "anilist_popularity"),
        ("1", "anilist_trending"),
        ("21", "anilist_popularity"),
        ("21", "anilist_trending"),
    }


@pytest.mark.asyncio
async def test_steam_collector_stores_mapped_games_only(settings: Settings) -> None:
    init_engine(settings)
    factory = get_session_factory()
    provider = FakeSteamProvider({"730": 18422, "570": 9000})
    clock = FrozenClock(datetime(2026, 12, 22, 18, 0, tzinfo=UTC))

    async with factory() as session:
        await _reset_mentions(session)
        await seed_collection_defaults(session)
        empty = await SteamCollector(provider, clock).collect(session)
        unmapped = Title(kind="game", name_en="Dota 2", name_uk="Dota 2", external_id="570")
        mapped = Title(
            kind="game",
            name_en="Counter-Strike 2",
            name_uk="Counter-Strike 2",
            external_id="730",
        )
        session.add_all([unmapped, mapped])
        await session.flush()
        ticker = (await session.execute(select(Ticker).where(Ticker.symbol == "7974.T"))).scalar_one()
        session.add(TitleTicker(title_id=mapped.id, ticker_id=ticker.id))
        await session.commit()
        stored = await SteamCollector(provider, clock).collect(session)
        again = await SteamCollector(provider, clock).collect(session)
        rows = (
            await session.execute(
                select(Title.external_id, MentionSnapshot.snapshot_date, MentionSnapshot.value)
                .join(MentionSnapshot, MentionSnapshot.title_id == Title.id)
                .order_by(Title.external_id)
            )
        ).all()
        payload = await latest_mention_payloads(session)

    await dispose_engine()

    assert empty == "steam:0:failed:0"
    assert stored == "steam:1:failed:0"
    assert again == "steam:1:failed:0"
    assert provider.calls == ["730", "730"]
    assert len(rows) == 1
    assert rows[0].external_id == "730"
    assert rows[0].snapshot_date == date(2026, 12, 22)
    assert Decimal(str(rows[0].value)) == Decimal("18422")
    assert payload[0]["source"] == "steam"
    assert payload[0]["title"] == "Counter-Strike 2"


@pytest.mark.asyncio
async def test_public_mentions_return_every_latest_title_and_stored_history(api_client) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _reset_mentions(session)
        titles = []
        for index in range(26):
            title = Title(
                kind="anime",
                name_en=f"Title {index:02d}",
                name_uk=f"Title {index:02d}",
                external_id=str(1000 + index),
            )
            session.add(title)
            titles.append(title)
        one_piece = Title(kind="anime", name_en="ONE PIECE", name_uk="ONE PIECE", external_id="21")
        session.add(one_piece)
        await session.flush()
        for title in [*titles, one_piece]:
            session.add(
                MentionSnapshot(
                    title_id=title.id,
                    snapshot_date=date(2026, 12, 22),
                    source="anilist_trending",
                    value=Decimal("10"),
                )
            )
            session.add(
                MentionSnapshot(
                    title_id=title.id,
                    snapshot_date=date(2026, 12, 23),
                    source="anilist_trending",
                    value=Decimal("12"),
                )
            )
            session.add(
                MentionSnapshot(
                    title_id=title.id,
                    snapshot_date=date(2026, 12, 23),
                    source="anilist_popularity",
                    value=Decimal("100"),
                )
            )
        await session.commit()

    latest = await api_client.get("/api/v1/mentions")
    history = await api_client.get("/api/v1/mentions/history")

    assert latest.status_code == 200
    latest_titles = {item["title"] for item in latest.json()["items"]}
    assert "ONE PIECE" in latest_titles
    assert len(latest_titles) == 27
    assert {item["snapshot_date"] for item in latest.json()["items"]} == {"2026-12-23"}
    assert history.status_code == 200
    history_days = {
        item["snapshot_date"]
        for item in history.json()["items"]
        if item["title"] == "ONE PIECE" and item["source"] == "anilist_trending"
    }
    assert history_days == {"2026-12-22", "2026-12-23"}

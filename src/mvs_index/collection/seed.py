from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.db.models import CollectionSetting, Ticker

# Starter universe so collection has symbols before admin ticker editing exists.
# The rewrite plan still leaves the long-term list open.
STARTER_TICKERS: tuple[tuple[str, str, str, str, str], ...] = (
    ("7974.T", "Nintendo", "Nintendo", "XTKS", "JPY"),
    ("6758.T", "Sony Group", "Sony Group", "XTKS", "JPY"),
    ("7832.T", "Bandai Namco", "Bandai Namco", "XTKS", "JPY"),
    ("9684.T", "Square Enix", "Square Enix", "XTKS", "JPY"),
    ("4816.T", "Toei Animation", "Toei Animation", "XTKS", "JPY"),
    ("9468.T", "KADOKAWA", "KADOKAWA", "XTKS", "JPY"),
    ("9602.T", "Toho", "Toho", "XTKS", "JPY"),
    ("NFLX", "Netflix", "Netflix", "XNAS", "USD"),
    ("DIS", "Disney", "Disney", "XNYS", "USD"),
)

# Run shortly after each exchange close. Tokyo 15:30 JST, US 16:00 local.
STARTER_SCHEDULE: tuple[tuple[str, str], ...] = (
    ("XTKS", "16:00"),
    ("XNYS", "16:30"),
    ("XNAS", "16:30"),
)


async def seed_collection_defaults(session: AsyncSession) -> None:
    for exchange, run_at in STARTER_SCHEDULE:
        existing = await session.get(CollectionSetting, exchange)
        if existing is None:
            session.add(CollectionSetting(exchange=exchange, enabled=True, run_at_local=run_at))

    ticker_count = await session.scalar(select(func.count()).select_from(Ticker))
    if not ticker_count:
        for symbol, name_en, name_uk, exchange, currency in STARTER_TICKERS:
            session.add(
                Ticker(
                    symbol=symbol,
                    name_en=name_en,
                    name_uk=name_uk,
                    exchange=exchange,
                    currency=currency,
                    active=True,
                )
            )
    await session.commit()

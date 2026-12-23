# Daily prices, FX rates, and ticker news

The worker stores daily prices, dated FX rates, and current Yahoo headlines. The API only reads what the worker stored.

## Prices

Daily bars go through a provider interface. Yahoo via `yfinance` is the primary source. Stooq CSV is the fallback. History is backfilled when a ticker has no stored bars.

Each row uses the ticker exchange's session date. Tokyo closes at 15:30 JST. US markets close later. Collection for a session starts after that exchange close, and after the stored run time when one is set.

## FX

- USD/JPY is the ECB rate for that date, fetched from Frankfurter.
- USD/UAH is the official NBU rate for that date.
- Conversion uses the rate for the price session date.
- If a rate is missing, the older published rate is kept and its date is shown. A fixed number is never substituted.

## News

Ticker news comes from Yahoo through `yfinance`. Each stored item keeps the headline, link, source, and time. The same link for the same ticker is stored once.

Collection stores the headlines Yahoo currently lists. It does not backfill older news and does not request a historical range.

## Out of scope here

AniList, Steam, sentiment, and trend rules stay for later issues.

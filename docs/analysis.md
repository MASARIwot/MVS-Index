# Facts, trends, and the demo journal

The worker stores checkable facts, mention trends, and a versioned demo trend. The API only reads those stored rows. Opening a page does not compute a new call and does not call a model.

## Facts

For each ticker's latest stored session the worker stores:

- day price change
- period price change, up to 20 sessions
- volume
- news sentiment: the average of scored headlines in that session
- the ticker day move versus the index day move

A session uses only news after the previous exchange close and at or before this exchange close. Tokyo closes at 15:30 JST. US markets close later. News after that close stays out of the session.

Missing sentiment does not block the other facts. An empty `OPENAI_API_KEY` leaves headlines unscored, and `news_sentiment` stays empty.

## Index

The first index version uses equal weights of active tickers that already have prices, base currency USD, and start value 100. The start date is the latest first session among those tickers. A later composition change is admin work and is not part of this slice. If a dated FX rate is missing, the index is skipped and `vs_index` stays empty.

## Trends

A title trend compares the latest mention snapshot with the previous snapshot for the same source. When that title is mapped to a ticker, the stored row also keeps the ticker price change between those two dates.

A ticker trend sums mapped titles for one source, then uses the same comparison.

If only one snapshot exists, the row is stored with history status `short`.

## Demo trend

The rule version is `demo-trend-v1`. It looks 5 trading sessions ahead on the ticker exchange. Inputs are:

- price impulse over 5 sessions
- slope of the 7-session sentiment series
- mention change over 7 snapshots

Each input votes up, flat, or down. The full rule needs at least two agreeing votes. There is no model.

If price history is too short, the stored mode is `insufficient` and the site says data is still short. If sentiment or mention history is thin, the stored mode is `price_only` and the demo uses price impulse alone.

Each call is written to `demo_trend_calls` with the rule, inputs, and horizon end. When a close exists on the horizon end, the journal stores the later result as up, flat, or down.

The public label is: Demo, not a buy signal.

## Daily digest

After facts, trends, and the demo journal, the worker writes one digest in English and one in Ukrainian. The digest uses stored prices, the stored index, stored headlines, and stored title trends. A title without a stored ticker mapping is listed without a symbol. The worker does not invent prices, mappings, or events.

The digest does not call OpenAI. If stored prices and the index are both missing, the worker stores an unavailable digest in both languages.

The API only reads the stored digest. See [telegram.md](telegram.md).

## Stored history for charts

`GET /api/v1/prices/history?symbol=` returns that ticker's stored daily closes in date order. `GET /api/v1/index/history` returns the stored index values for the latest index version. `GET /api/v1/mentions` returns every stored title snapshot for the latest snapshot day, including `title_id`. `GET /api/v1/mentions/history` returns the stored daily snapshots only, in title and date order, also with `title_id`. It covers the 90 days ending on the latest snapshot; `from` and `to` select another range of up to 90 days, and `truncated` reports older rows. The public `/ranking` page reads those stored mention rows. It does not add a year, a score, a missing day, or a live AniList lookup. `GET /api/v1/trends` includes `title_id` on title rows. `GET /api/v1/titles/{title_id}` returns one stored title: names, poster link when the file exists, latest stored popularity and trending, stored history, calendar dates for that title, anime headlines that already contain the stored title, and company links only from stored mappings. These routes only read rows the worker already stored. They do not collect a new bar, recompute the index, fill a missing day, or call a model. An unknown symbol or title returns 404. A known ticker with no stored closes returns an empty `items` list.

The public `/prices` page and `/companies/{symbol}` share a history view. Its chart and table show the same stored sessions for the selected range: 1 month, 3 months, 1 year, or all stored history, counted back from the latest stored session. Hover, tap, and keyboard selection show a stored session, its value, and its stale mark. Dates are Ukrainian. The view does not add missing days or demo entries to the chart.

## Out of scope here

The `anime_bot` change, DNS, and VPS deploy stay for later issues. The fan calendar is described in [calendar.md](calendar.md). Company cards are described in [companies.md](companies.md). Favorites are described in [favorites.md](favorites.md).

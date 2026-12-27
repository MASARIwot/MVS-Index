# Daily prices, FX rates, ticker news, anime news, calendar dates, and mention snapshots

The worker stores daily prices, dated FX rates, current Yahoo headlines, current Anime News Network headlines, upcoming AniList calendar dates, daily AniList and Steam snapshots, and stored AniList poster files. The API only reads what the worker stored.

## Prices

Daily bars go through a provider interface. Yahoo via `yfinance` is the primary source. Stooq CSV is the fallback. History is backfilled when a ticker has no stored bars.

Each row uses the ticker exchange's session date. Tokyo closes at 15:30 JST. US markets close later. Collection for a session starts after that exchange close, and after the stored run time when one is set.

Trading days for NYSE, Nasdaq, and Tokyo come from the `exchange-calendars` library, including weekends, exchange holidays, and Tokyo's closures from 31 December through 3 January. The library generates calendars for the years requested. Rebuilding the image installs the latest compatible library release, which includes corrections for newly announced exceptional closures.

Each failed provider request is logged with the ticker, requested date range, provider, and a sanitized error. API keys and URL query strings are redacted.

## FX

- USD/JPY is the ECB rate for that date, fetched from Frankfurter.
- USD/UAH is the official NBU rate for that date.
- Conversion uses the rate for the price session date.
- If a rate is missing, the older published rate is kept and its date is shown. A fixed number is never substituted.

## News

Ticker news comes from Yahoo through `yfinance`. Each stored item keeps the headline, link, source, and time. The same link for the same ticker is stored once.

Collection stores the headlines Yahoo currently lists. It does not backfill older news and does not request a historical range.

## Anime news

Anime headlines come from Anime News Network, Yomimono, Anime Newswire, and Cosmonauta Geek. No API key is required. Each stored item keeps the original headline, link, source, and time. See [anime news sources](anime-news-sources.md) for publisher terms, deduplication, and summarization permissions. See [news summaries](news-summaries.md) for stored bilingual summaries.

The ANN RSS feed does not include images. When an ANN item is new or still has no image, the worker reads that article page and stores the published `og:image` URL when ANN provides one. A missing or unsafe image is left empty.

Collection stores the items the feeds currently list. It does not backfill older news. If one feed fails, the worker continues collecting the other feeds.

Ticker Yahoo headlines stay in `news_items`. Anime headlines stay in `anime_news_items`. MelodicVoice stories stay in `melodic_voice_stories` and are written by admin, not collected. The public title page reads anime headlines from `GET /api/v1/anime-news`. Yahoo ticker headlines stay on `GET /api/v1/news`. Published MelodicVoice stories are read from `GET /api/v1/melodicvoice`.

## AniList

Twice per UTC day, the worker stores current AniList `trending` and `popularity` for the top 10 trending and top 10 popular titles, plus every anime title already saved with an AniList id. Saved titles that are not on those charts are fetched in batches of at most 50. The public AniList API requires no account or token. The worker asks for today's `Media` fields only. It does not request AniList `trends` history and does not write snapshot dates before the collection day.

The first worker cycle after 00:00 UTC and the first after 12:00 UTC start a collection. The schedule is stored in `service_status`, so it survives worker restarts. A collection is marked complete only when both chart requests and every saved-title batch succeed. If a request fails, successful results are stored and previously stored data remains available. Other failures are retried after five minutes, or in the next collection window if that starts sooner.

When any AniList collector receives HTTP 429, all AniList collectors, including poster downloads, pause until `Retry-After` has elapsed. If that header is missing or invalid, they wait one minute. The cooldown is stored in `service_status`. The worker continues with other sources and resumes AniList collection on a later cycle. Logs identify the collector and HTTP status without recording response bodies or credentials. Poster downloads are optional and do not prevent a snapshot collection from completing; missing posters are requested again during a later collection.

AniList titles are stored so snapshots have a title row. The worker does not link those titles to tickers.

When AniList publishes a cover URL, the worker downloads that image once and stores the file under `POSTER_DIR`. The title row keeps the public link, such as `/posters/21.jpg`. The public site reads that stored link. A visitor browser does not call AniList for posters. If no poster file exists, the card keeps the empty state. The worker does not invent a cover.

### Title details

The worker collects descriptive metadata only for anime titles already stored with a valid AniList ID. Each existing worker cycle requests at most one batch of 25 titles that need metadata. Each title is refreshed after 24 hours, and the refresh time is stored in Postgres so it survives restarts. New stored titles are collected during a subsequent cycle.

The separate `title_details` table stores a short plain-text description, genres, average score, main animation studios with their AniList IDs, prequels and sequels, format, season and year, release status, and total episodes. These records do not change popularity or trending snapshots, admin studio records, or company and ticker mappings. Related titles are not added to the database.

The same request asks for all `studios`. Main animation studios remain in `title_details.studios`; the remaining companies are stored in `title_details.other_studios` with their AniList IDs and names, deduplicated by ID. This adds no scheduled requests.

Each successful collection records the names of the stored fields in `title_details.collected_fields`. The current field names come from `AniListDetails`, so adding a field there automatically makes older records incomplete; the collector must also persist that field. On each worker cycle, the existing title-details collector selects previously collected titles whose recorded fields do not include every current field, even if their daily refresh is not due. These titles share the same batch of up to 25 titles and the same AniList request. Null values and empty lists count as collected data. Once a title is complete, subsequent cycles do not repeat this refresh, and the title returns to its normal 24-hour schedule.

This collector uses the shared AniList cooldown and `Retry-After` handling. Other request failures preserve previously stored metadata and are retried after 15 minutes. If AniList omits a requested title during a normal daily refresh, its previous metadata remains and the worker checks again after 24 hours. During a refresh of incomplete titles, omitted titles and titles with missing or malformed response fields preserve their previous metadata and are retried after 15 minutes; complete titles in the same response are saved. The retry time is stored in `title_details.backfill_retry_at` and survives worker restarts.

`GET /api/v1/titles/{id}` returns available stored metadata in `details` and omits missing fields. A related title includes a local `title_id` only when MVS-Index currently stores that anime title. The API and title page read only Postgres.

## Steam

Each day the worker stores the current Steam player count for games an admin mapped to a ticker. The public player-count endpoint has no history, so earlier days are not reconstructed.

If the title-to-ticker mapping is empty, Steam stores nothing. The rewrite plan and the starter ticker seed name companies, not game titles, so this slice does not invent a starter game catalog.

## Calendar

Upcoming anime premieres and season finales come from AniList GraphQL, the same public source as the daily title snapshots. No API key is required. The worker stores a premiere when AniList published a complete `startDate`, and a season finale when it published a complete `endDate`, inside the next 90 days. Incomplete dates are skipped. Collected rows update when AniList moves a date. Calendar collection uses `CALENDAR_INTERVAL_SECONDS`, default six hours, and does not share the 30-second worker cycle. Details are in [calendar.md](calendar.md).

A separate episode collector stores published AniList episode numbers and airing instants for the next nine days. `EPISODE_INTERVAL_SECONDS` defaults to one hour. These rows are stored in `episode_airings` and shown at `/calendar/episodes`. The same collection stores missing title covers returned by AniList in `POSTER_DIR`, reusing any poster already stored for the title.

## Title mapping

There is no reliable public API that links a title to a ticker. That link stays in the admin `title_tickers` table. Company cards read those stored links, plus studio links, as described in [companies.md](companies.md).

## Out of scope here

Headline sentiment is described in [sentiment.md](sentiment.md). Facts, trends, and the demo journal are described in [analysis.md](analysis.md). The fan calendar is described in [calendar.md](calendar.md). Company cards are described in [companies.md](companies.md). Favorites are described in [favorites.md](favorites.md).

## Additional anime data sources

The worker also collects supplemental anime data from the sources described in [anime-sources.md](anime-sources.md).

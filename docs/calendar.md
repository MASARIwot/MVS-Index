# Fan calendar

The worker stores upcoming premieres and season finales from AniList. Admin can still add premieres, season finales, studio announcements, and game releases. The worker does not invent dates, titles, or events.

Each stored event keeps:

- the event date
- the kind: `premiere`, `season_finale`, `studio_announcement`, or `game_release`
- the title in English and Ukrainian
- the related ticker or title, when that link is known

AniList is the public source already used for daily title snapshots. The worker asks AniList GraphQL for anime whose published `startDate` or `endDate` falls in the next 90 days. A date is stored only when AniList published the year, month, and day. A year-only or month-only date is skipped. English or romaji titles are stored as published. AniList does not publish Ukrainian titles, so the Ukrainian label uses that same published name until a later translation exists.

Collected rows keep the AniList id and kind, so a later worker cycle updates a moved date instead of inserting a second row. Upcoming collected rows that AniList no longer lists are removed. Past collected rows stay for the feed. Admin rows are left alone. Studio announcements and game releases stay admin-owned, because this project has no public source for those kinds.

The worker cycle stays on `WORKER_INTERVAL_SECONDS`, default 30 seconds, for prices and the other collectors. Calendar dates change rarely, so the calendar collector has its own interval. `CALENDAR_INTERVAL_SECONDS` defaults to 21600 seconds, six hours. A worker cycle skips the AniList calendar window until that interval has passed since the last successful calendar collection. A failed calendar fetch is retried on a later cycle.

An empty calendar is valid. If AniList currently publishes no complete upcoming dates, and admin has stored none, the public calendar stays empty. If the AniList request fails, the worker stores nothing new for that run and keeps the dates already saved.

## Admin

Create and edit events on the loopback admin after sign-in. Public `/admin` stays closed. Writes need the admin gateway header, a session cookie, and `X-CSRF-Token`. Related tickers and titles must already exist. This slice does not add title or ticker editing. A later calendar collection refreshes collected AniList rows from the source.

## Public page

`GET /api/v1/calendar` returns stored events ordered by date. Optional `from` and `to` dates keep only stored events in that inclusive window. Each item includes `poster_url` only when the related title already has a stored poster file. The public calendar page shows one Monday–Sunday week of those stored events, with Ukrainian weekday and date headers, previous week, next week, a return to the current week, and a kind filter. A day with no stored event stays visible. Each card shows the stored poster when a file exists, otherwise the empty poster slot, the Ukrainian kind, the stored title, and a company link only when a ticker is stored on the event. The page does not show a clock time, episode number, streaming source, countdown, bookmark, or watched check. The title page at `/` still shows the nearest stored upcoming events from the full stored list in the existing card treatment. If no poster file exists, the card keeps a quiet empty poster slot. Opening either page does not fetch poster images from AniList and does not call AniList. An empty calendar is a valid empty week on `/calendar`. The site does not invent dates, titles, or events.

## Out of scope here

DNS, VPS deploy, and OpenAI keys. The “what came out” feed is described in [feed.md](feed.md). Company cards are described in [companies.md](companies.md). Favorites are described in [favorites.md](favorites.md). The Yuko read routes are described in [telegram.md](telegram.md).

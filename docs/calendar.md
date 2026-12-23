# Fan calendar

Admin stores premieres, season finales, studio announcements, and game releases. Until a stable source exists, those dates are not collected from the network.

Each stored event keeps:

- the event date
- the kind: `premiere`, `season_finale`, `studio_announcement`, or `game_release`
- the title in English and Ukrainian
- the related ticker or title, when that link is known

An empty calendar is valid. The worker does not invent events.

## Admin

Create and edit events on the loopback admin after sign-in. Public `/admin` stays closed. Writes need the admin gateway header, a session cookie, and `X-CSRF-Token`. Related tickers and titles must already exist. This slice does not add title or ticker editing.

## Public page

`GET /api/v1/calendar` returns stored events ordered by date. The public calendar page lists each stored upcoming event next to its date. The title page at `/` shows the nearest stored upcoming events from that same list. An empty calendar is a valid empty state on both pages. The site does not invent dates, titles, or events.

## Out of scope here

DNS, VPS deploy, and OpenAI keys. The “what came out” feed is described in [feed.md](feed.md). Company cards are described in [companies.md](companies.md). Favorites are described in [favorites.md](favorites.md). The Yuko read routes are described in [telegram.md](telegram.md).

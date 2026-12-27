# Company cards

Admin links titles and studios to a ticker. There is no reliable public API for that link, so the mapping is stored, not inferred.

Title links reuse the existing `title_tickers` table. Studio links are stored in `studio_tickers`. A mapping is written only when admin creates it. Seed data does not invent titles, studios, or links.

Each company card keeps:

- the ticker symbol and company names
- the titles linked to that ticker
- the studios linked to that ticker

An unmapped ticker still has a card. Its title and studio lists stay empty.

## Admin

After sign-in, the loopback admin can add a title or studio and map either one to a ticker. Public `/admin` stays closed. Writes need the admin gateway header, a session cookie, and `X-CSRF-Token`. Titles and studios must already exist before they can be mapped. This slice does not add ticker editing.

## Public page

`GET /api/v1/companies` returns one card per stored ticker. `GET /api/v1/companies/{symbol}` returns that ticker's card, or 404 when the ticker is unknown. The public prices page opens that card at `/companies/{symbol}`.

## AniList studio mapping suggestions

The admin interface suggests mappings from stored AniList studios and other production companies to tracked companies. Suggestions compare names and include a small local list of possible related companies, such as Aniplex for Sony Group. AniList provides no ticker or ownership data, so every suggestion requires an admin decision.

Confirming a suggestion, or choosing a studio and ticker manually, writes to `anilist_studio_tickers`. The mapping is keyed by AniList studio ID. Company cards and title pages combine these confirmed mappings with existing manual title links, without duplicating titles. New titles associated with the same studio appear after the daily details collection. An admin can remove a confirmed mapping.

These mappings do not write to `title_tickers` or `studio_tickers`. Collection, feeds, and analysis that read those existing tables continue to use their manual mappings.

`GET /api/v1/studios/{anilist_studio_id}` returns only stored titles associated with that AniList studio ID. The public page is `/studios/{anilist_studio_id}`. Neither reads AniList.

## Out of scope here

DNS and VPS deploy. The “what came out” feed is described in [feed.md](feed.md). Favorites are described in [favorites.md](favorites.md). The Yuko read routes are described in [telegram.md](telegram.md).

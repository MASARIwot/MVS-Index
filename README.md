# MVS-Index

MVS-Index links anime and game titles to company stocks. This repository is the rewrite of the earlier anime-stock dashboard.

The walking skeleton starts nginx, the FastAPI `api`, and the `worker`. Production uses the existing Postgres server with a separate database and a non-superuser role. A local Postgres 16 is only for development and tests.

## What starts

| Process | Role |
|---|---|
| `nginx` | Serves the public static site and proxies `/api/` to FastAPI. Admin is bound to `127.0.0.1` only. |
| `api` | Reads stored data and accepts admin login. Does not collect prices or call a model. |
| `worker` | Collects daily prices, dated FX rates, current Yahoo headlines, current Anime News Network headlines, upcoming AniList calendar dates, and daily AniList and Steam snapshots, scores stored headlines when an OpenAI key is set, then stores facts, trends, the demo journal, the daily digest, and a heartbeat. |

Postgres is not a second production process. See [docs/database.md](docs/database.md) for the one-time database and role create step.

The public home at `/` is the anime title page. It reads stored anime titles, stored poster links, stored Anime News Network headlines, stored title trends, and the nearest stored upcoming calendar events. Search looks through those stored titles and headlines. The home poster strip shows at most 6 titles from the latest stored AniList snapshot, ranked by popularity or trending, with the rank and value on each poster. It does not list every stored cover. A home poster, a search poster, a popularity row, and a release card open `/titles/{title_id}`. That page shows only stored facts for the title: poster or the empty poster state, the latest popularity and trending with the snapshot date, a chart of that title’s stored days with a popularity or trending switch, one newest-first feed of stored snapshot changes, matching calendar dates, and headlines that already contain the stored title, and a company link only when a mapping is stored. A missing stored day stays a gap. When stored, the title page also shows a short plain-text description, genres, average score, main animation studios, release facts, and previous and next seasons from AniList. Related titles link to local pages only when those titles are stored. The page does not invent history, air times, or scores. Title cards show the poster file stored on the server. If no poster file exists, the card keeps the empty state. Opening a page does not fetch poster images from AniList. The nearest upcoming events are grouped by stored date and show the kind, title, and a stored poster when that file exists. If no upcoming dates are stored, the title page shows an empty calendar state. `/news` lists published MelodicVoice stories separately from stored Anime News Network headlines and stock headlines. A published story opens at `/melodicvoice/{id}` and shows only the stored title, published time, and plain-text body. The home news column starts with the latest published MelodicVoice story when one exists, followed by the five newest anime headlines. An empty story list is valid. `/ranking` is the public anime ranking of stored titles. It ranks the latest stored AniList popularity or trending snapshot among stored titles, shows the snapshot date, and lets a visitor compare stored daily values for up to 5 titles. Bars, a list, and a line stay available. The line uses only stored days. A title with one stored day shows that value and does not get a made-up line. A missing day stays a gap. The page shows no year filter and no episode scores. Opening it does not call AniList. `/popularity` is the aggregate anime popularity index, calculated from stored AniList snapshots; see [docs/popularity.md](docs/popularity.md). `/prices` is the anime index page: stored index history as a chart or a table, with range controls, one table of company prices, and a link from each company row to that company chart. `/calendar` shows one Monday–Sunday week of stored premieres and finales, `/calendar/episodes` shows stored upcoming episode airing times, and `/favorites` keeps browser marks. A ticker opens `/companies/{symbol}` with stored closes from `GET /api/v1/prices/history`. The accepted screen demo remains at `/demo/`. Opening a page does not call a model.

Admin login, cookie flags, CSRF, and the rate limit are described in [docs/admin.md](docs/admin.md). Until DNS and HTTPS exist, open admin only through an SSH tunnel. The public IP serves the public site and the public API.

Image publish and the OVH test deploy are described in [docs/deploy.md](docs/deploy.md). Daily prices, dated FX rates, ticker news, anime news, calendar dates, and mention snapshots are described in [docs/collection.md](docs/collection.md). Headline sentiment is described in [docs/sentiment.md](docs/sentiment.md). Facts, trends, and the demo journal are described in [docs/analysis.md](docs/analysis.md). The fan calendar is described in [docs/calendar.md](docs/calendar.md). The “what came out” feed is described in [docs/feed.md](docs/feed.md). Additional anime data sources are described in [docs/anime-sources.md](docs/anime-sources.md). Company cards are described in [docs/companies.md](docs/companies.md). Favorites are described in [docs/favorites.md](docs/favorites.md). The Yuko read routes are described in [docs/telegram.md](docs/telegram.md).

## Local run

```bash
cp .env.example .env
mkdir -p secrets
python -m mvs_index.admin.hash_password > secrets/admin_password_hash
chmod 644 secrets/admin_password_hash
# Fill DATABASE_URL, SESSION_SECRET, ADMIN_GATEWAY_TOKEN
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build
```

- Public site: http://127.0.0.1:8088
- Screen demo: http://127.0.0.1:8088/demo/
- Admin (loopback): http://127.0.0.1:8080
- API health: http://127.0.0.1:8088/healthz

Generate the admin hash:

```bash
python -m mvs_index.admin.hash_password
```

## Tests

Unit tests do not need the network. Integration tests need Postgres 16.

```bash
python -m pip install -e ".[dev]"
pytest -q
```

CI runs the same tests against Postgres 16.

## Deploy

On `main`, GitHub Actions publishes `ghcr.io/masariwot/mvs-index-api` and `ghcr.io/masariwot/mvs-index-nginx`, then can deploy those images to the OVH test VPS. Manual dispatch needs `confirm_target=ovh-test`. The four SSH secret names are listed in [docs/deploy.md](docs/deploy.md). Secret values are not stored in this repository.

## Layout

- `src/mvs_index/collection` — daily prices, dated FX rates, current Yahoo headlines, current Anime News Network headlines, upcoming AniList calendar dates, daily AniList and Steam snapshots, and stored AniList poster files
- `src/mvs_index/analysis` — index, FX by date, trading day, headline sentiment, facts, trends, demo trend, daily digest
- `src/mvs_index/calendar` — fan calendar events from AniList collection and admin writes
- `src/mvs_index/feed` — public what-came-out rows from stored calendar events, mapped prices, and that day’s headlines
- `src/mvs_index/companies` — admin-owned title and studio links for company cards
- `src/mvs_index/favorites` — stored studios, games, and company links for browser favorites
- `src/mvs_index/api` — FastAPI public and admin HTTP
- `src/mvs_index/site` — static public and admin pages
- `src/mvs_index/worker` — scheduler loop
- `src/mvs_index/db` — models, pool, migrations

Secrets stay in the environment. They are not stored in this repository.

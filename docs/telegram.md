# Yuko read API

Yuko reads MVS-Index on the shared Docker network. She does not query the stock database and does not start collection. The public GET routes stay under `/api/v1`.

The API container already joins the external network `mvs-shared`. On that network the API process listens on port 8000. A later `anime_bot` change can set `STOCK_API_URL` to `http://api:8000`. This repository does not change the bot.

## Routes

| Route | What it reads |
|---|---|
| `GET /api/v1/prices` | Latest stored close for each ticker. Optional `symbol` query returns one ticker. |
| `GET /api/v1/index` | Latest stored index value. |
| `GET /api/v1/digest` | Latest stored daily digest in Ukrainian and English. |

`GET /api/v1/prices` is the existing public price route. The site still reads `as_of` and `items`. Index and digest had no public route before this change.

## Telegram fields

Every one of those responses includes:

- `as_of`
- `session_date`
- `currency`
- `stale`
- `text.uk` and `text.en`

Price items keep the earlier close, session, and currency fields, and also include `stale` and bilingual `text`.

The demo label stays `Demo, not a buy signal.` The Ukrainian line is `Демо, не сигнал купувати.` This is not financial advice.

## Digest

The worker writes the digest after the daily collection and analysis. Both languages are stored in `digests`. The API only reads those rows. A request does not call OpenAI and does not recompute the digest.

The digest is factual: stored closes, stored day changes when facts exist, the stored index, stored headlines, and stored title mention trends. An empty OpenAI key does not block the digest. If stored prices and the index are both missing, the stored digest status is `unavailable`.

## Out of scope here

The `anime_bot` PR, DNS, TLS, public admin, invented studios or ticker links, and VPS deploy.

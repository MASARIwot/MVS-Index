# Favorites

A visitor marks studios and games in the browser. The public page then shows the companies linked to those marks through admin mappings. The first version needs no account.

Favorites stay in the browser `localStorage` under `mvs-index.favorites`. The value is the marked studio ids and game ids. The server does not store a favorite list and does not require a login.

## Catalog

`GET /api/v1/favorites` returns stored studios and stored games. Each row includes the companies already mapped in admin. Anime titles are not markable here. Seed data does not invent studios, games, or ticker links.

If a stored studio or game has no mapping, it can still be marked. Its company list stays empty.

## Public page

The public favorites page reads that catalog, lets the visitor mark rows that exist in stored data, and lists the linked companies. Unknown ids in the browser store are dropped. If nothing is mapped, the company list stays empty.

## Out of scope here

Accounts, DNS, and VPS deploy. Company cards are described in [companies.md](companies.md). The Yuko read routes are described in [telegram.md](telegram.md).

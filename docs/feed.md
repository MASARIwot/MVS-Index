# What came out

The public feed lists stored calendar events. A new season, finale, studio announcement, or game release appears only when that event is already in the calendar. The worker stores upcoming AniList premieres and finales. Admin can still add other dates.

Each feed row keeps:

- the stored calendar event
- the mapped company, when the event already stores a ticker or the related title already has an admin title-to-ticker link
- that company’s stored close for the event date, when that price row exists
- that company’s stored headlines for the same day, when those news rows exist

A company is not inferred from a title name. A missing price or headline stays missing. An earlier close is not substituted.

An empty calendar is valid. The feed then stays empty. Seed data does not invent events, studios, games, ticker links, or prices.

## Public page

`GET /api/v1/feed` returns stored events whose date is already past, newest first. Today’s stored date is not past. The public calendar page lists each of those events next to the mapped company price and that day’s headlines. Future stored dates stay on the week calendar and do not appear in `Що вийшло`.

## Out of scope here

Yuko, DNS, TLS, public admin, and inventing calendar rows. The fan calendar is described in [calendar.md](calendar.md). Company cards are described in [companies.md](companies.md).

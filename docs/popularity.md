# Anime popularity index

`/popularity` shows the aggregate popularity of the stored anime catalog. It is separate from the stock index on `/prices` and the per-title ranking on `/ranking`.

`GET /api/v1/popularity` reads only stored database data. It accepts an optional UTC `day` and the filters `format`, `status`, `genre`, `season`, `year`, and `studio`. Filters are combined. The value `__unknown__` selects titles whose value for that filter is unknown. Without `day`, the endpoint returns the latest stored day.

For each UTC day, the index sums `anilist_popularity` across anime titles that have a snapshot on that day. A stored zero is included. Days without snapshots are omitted, and daily totals are not added together.

Each day is compared with the previous stored day that has data for the same filters. The change consists of the change among titles present on both days, the popularity of entering titles (including returning titles), and the negative popularity of leaving titles.

The current UTC day is provisional. A day is marked partial when the latest AniList collection for that snapshot day failed or was incomplete. The worker retains these daily markers in `service_status` and clears a day's marker after a successful collection for that day. Earlier collection failures that were already overwritten cannot be reconstructed.

All filters, breakdowns, episode counts, and scores use current title metadata, including for historical days. Genre and studio groups overlap. Upcoming episode airings and matched anime news are current context for all stored anime matching the filters.

The endpoint calculates the index on read. No additional collection or database migration is required.

History and `available_days` cover the latest 90 stored days. A requested `day` older than that returns the 90 stored days ending on it. Changes and missing-title counts still consider earlier data.

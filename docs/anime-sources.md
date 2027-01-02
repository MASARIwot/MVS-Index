# Additional anime data sources

AniList remains the primary source. The worker collects additional data for anime titles that the site already tracks, independently of the primary collection cycle. Collection starts automatically after deployment. The API and visitors read only stored data.

## Sources

| Source | Data | Refresh | Configuration |
|---|---|---|---|
| [Fribb/anime-lists](https://github.com/Fribb/anime-lists) | Cross-provider identifiers, seasons, and episode offsets | Weekly | None |
| [Wikidata](https://www.wikidata.org/) | Cross-provider identifiers, Ukrainian titles, genres, dates, and production companies | Weekly | None |
| [Anime News Network Encyclopedia](https://www.animenewsnetwork.com/encyclopedia/api.php) | Titles, genres, descriptions, dates, studios, companies and their roles, and its own rating | Weekly | None |
| [Shoboi Calendar](https://docs.cal.syoboi.jp/about/) | Published Japanese broadcast times | Daily | None |
| [TVmaze](https://www.tvmaze.com/api) | Fallback metadata, published episode times, and missing posters | Every 2 days | None |
| [AnimeSchedule.net](https://animeschedule.net/api/v3/documentation) | Timed episodes, fallback metadata, and its own popularity | Metadata weekly; episodes daily | `ANIMESCHEDULE_API_KEY` |
| [TMDB](https://developer.themoviedb.org/) | Missing posters | Every 30 days | `TMDB_API_KEY` |
| [Media Arts Database](https://mediaarts-db.artmuseums.go.jp/) | Japanese titles, creators, publishers, and descriptions | Weekly | None |
| [Japanese Wikipedia](https://ja.wikipedia.org/) | Japanese titles, creators, publishers, and short article descriptions | Weekly | None |
| [Mikai](https://api.mikai.me/public/docs) | Ukrainian titles and descriptions, dubbing and subtitle teams, and its own popularity statistics | Daily | None |

`TMDB_API_KEY` accepts a TMDB v3 API key or a v4 read access token. Each optional source is disabled when its key is empty. Add keys to the server's `.env`, which Docker Compose passes to both `api` and `worker`, and recreate those services during a normal deployment. Set `SUPPLEMENTAL_SOURCES_ENABLED=false` to stop all supplemental collection.

AnimeSchedule.net and TMDB are used under their free, non-commercial terms. Commercial use requires separate permission from those providers.

## Matching and priority

Migration `0017_additional_anime_sources` adds separate tables linked to the existing `titles.id`, which does not change.

Identifiers are matched through stored AniList identifiers. The collectors do not match titles by name. Conflicting mappings, ambiguous seasons, and season-specific identifiers shared by several local titles remain unresolved. The read-only admin endpoint `/api/v1/admin/sources` and the admin panel show collection status and unresolved mappings.

Except for the Ukrainian text described under Mikai, AniList values take priority. Missing metadata is filled from Anime News Network, then Wikidata, AnimeSchedule.net, and TVmaze. Each stored field records its source and collection time. The title page links displayed supplemental data to the relevant entry.

Scores from other providers keep their original scale. Popularity from each provider is stored as a separate series. Episodes are stored only when the provider publishes a broadcast time. AniList episodes take priority, followed by AnimeSchedule.net, Shoboi Calendar, and TVmaze. Shoboi reruns are excluded. TVmaze shows with several seasons are used only when the whole series belongs to one tracked title.

Posters use AniList first, then TMDB, then TVmaze. An AniList poster collected later replaces a fallback poster.

Supplemental company names are displayed as credits only. Administrators continue to control all company, studio, and ticker mappings.

## Japanese reference data

Migration `0019_japanese_anime_sources` adds `japanese_source_records`. The Media Arts Database collector combines the official SPARQL endpoint with the official downloadable datasets for TV series, TV specials, and animated films. SPARQL also supplies video-package series for OVAs and some other titles. Japanese Wikipedia content comes from the MediaWiki API.

These collectors first use Wikidata cross-references. Without a cross-reference, they accept only a unique exact title that agrees with the known format and, for Media Arts Database, the known year. Unmatched and ambiguous records are stored for review and are listed by `/api/v1/admin/sources`. Only matched records appear in `supplemental.japanese` of `/api/v1/titles/{id}` and on the title page. This data is displayed separately and does not replace AniList values.

If GitHub returns HTTP 403 or a rate-limit response for the datasets, the collector pauses dataset downloads and continues with SPARQL. Media Arts Database requests wait at least 3 seconds between responses. Japanese Wikipedia requests wait at least 1.5 seconds. Both send the application's identifying User-Agent and persist cooldowns after rate-limit responses.

## Mikai Ukrainian data

Migration `0020_mikai_source` adds `mikai_records`, `mikai_stats`, `title_localization_overrides`, and `source_client_registrations`.

The collector asks `/resolve` only about the AniList IDs of titles MVS-Index already tracks and accepts a match only when Mikai returns the same ID. For each match it reads `/anime/{id}?include=releases`. It stores the Ukrainian title, description, dubbing and subtitle teams with episode counts and update dates, and popularity statistics. Video, player links, and images are not collected, and the collector never lists Mikai's catalog or creates titles.

On the title page, Mikai's Ukrainian title and a shortened Ukrainian description replace the English ones. The English description and the full Ukrainian one remain under "Додаткова інформація та джерела". The API exposes the imported data in `supplemental.mikai` of `/api/v1/titles/{id}`.

Imported text never overwrites `titles` or `title_details`. A Ukrainian title or description in `title_localization_overrides` takes priority and survives every refresh. A distinct Ukrainian name already stored in `titles.name_uk` also takes priority over Mikai.

`mikai_stats` keeps one snapshot per title per day with views, list users, and the Mikai and Hikka scores. This series is separate from the popularity index and does not affect its formula.

Every request sends the identifying `MVS-Index` User-Agent. The worker sends `POST /client` once and records success in `source_client_registrations`; a failed attempt does not stop collection and is retried after the next worker start. Requests are sequential with at least 1 second between them, unchanged cards are revalidated with `ETag`, and HTTP 429 starts a persistent cooldown that honors `Retry-After`.

Backfill starts when the worker starts after deployment. To verify it, check the `mikai` entry in `/api/v1/admin/sources`, or query `source_status` and `source_collections` for `mikai` and count rows in `mikai_records`.

## Failures and caching

Each provider has its own sequential rate limit and persistent cooldown. A failed request preserves previously stored data, subject to the provider's cache lifetime. Other providers continue collecting.

AnimeSchedule.net metadata and popularity expire after 14 days, and its episodes after 3 days. TMDB posters expire after 150 days, within TMDB's six-month limit. Expired images stop being served immediately. Removing an optional key hides that provider's data, and the worker deletes it on its next maintenance cycle.

## Attribution

- Fribb anime-lists: [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Redistributing an adapted mapping database requires following its share-alike terms.
- Wikidata: CC0.
- Anime News Network: pages showing its details credit Anime News Network and link to the corresponding Encyclopedia entry. Its images are not collected.
- AnimeSchedule.net: displayed data links to AnimeSchedule.net.
- TMDB: pages showing TMDB posters display the TMDB logo and the notice "This website uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB."
- Shoboi Calendar: episodes link to the corresponding Shoboi Calendar entry.
- TVmaze: displayed data links to TVmaze and its CC BY-SA license.

- Media Arts Database: credit the National Center for Art Research's Media Arts Database, link to the original record, and indicate that MVS-Index selected and arranged the data. See its [terms](https://mediaarts-db.artmuseums.go.jp/user_terms).
- Japanese Wikipedia: link to the article and its stored revision, credit its contributors, and retain the [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) license. Images are not collected.
- Mikai: displayed data carries the credit [Дані: mikai.me](https://mikai.me), and each translation names its teams. See its [terms](https://api.mikai.me/public/docs#terms).

## Sources not added

- **MyAnimeList:** its [API license](https://myanimelist.net/static/apiagreement.html) requires written authorization to combine the API with other services.
- **Kitsu:** its terms grant a personal license and restrict copying content to other websites.
- **Jikan:** the public unofficial MyAnimeList API was discontinued.
- **Tenrai:** an unofficial MyAnimeList API; MyAnimeList prohibits scraping.
- **AniDB:** requires a registered client and restricts use to non-commercial purposes.
- **Annict:** permits free use, but its content is mainly Japanese and overlaps with the integrated sources.
- **Shikimori:** primarily Russian-language and overlaps with the integrated sources.
- **anime-offline-database:** aggregates other providers, including AniList, and duplicates the identifier mappings from Fribb and Wikidata.
- **LiveChart:** no public API for upcoming timed episodes was found.

Identifiers for MyAnimeList, Kitsu, and AniDB may still be stored as links when Fribb or Wikidata provides them. No content is collected from those services.

## Shared time series

Migration `0021_timeseries` adds `mention_snapshots.collected_at`, `anime_news_items.first_seen_at` (both empty for older rows), and the `ts_*` tables for shared daily observations. The code lives in `src/mvs_index/timeseries/`.

Mikai snapshots are written to `mikai_stats` and `ts_observations` in the same transaction. Readers still use `mikai_stats`. When the worker starts, and once per UTC day, it copies any missing snapshots and reconciles both stores. `ts_runs` records collection, backfill, and reconciliation results, which appear in the admin sources panel. Mikai refreshes at 01:00 UTC each day. Changing a title's Mikai ID closes its link and keeps the earlier history in `ts_observations`.

Migration `0022_wikipedia_series` adds Wikipedia, AniList, and Steam series. A separate worker loop maintains them.

- **Franchise mapping.** Weekly, and whenever Wikidata IDs change, each title is followed up to 8 steps through `P179`, `P144`, `P8345`, and `P155` to one root, moving only through known work and franchise types. Articles in ja, uk, de, it, and pl come from that root, or from the highest work on the path when the root has none. Redirect sitelinks are skipped. `wiki_mappings` holds the outcome per title; `ambiguous` rows need manual review.
- **Page views.** After 06:00 UTC the collector fetches the last 7 days per article, or 365 days for a new article, which is fetched right away at any hour, at up to 60 requests a minute. Progress is saved per article. Omitted days after the first view are stored as inferred zeros only when the language edition is loaded, and unloaded days are retried hourly. An article with no views is checked through the MediaWiki API and marked `gone` if missing or redirected. A week of zeros after steady traffic is marked `suspect`. Set `WIKIPEDIA_PAGEVIEWS_ENABLED=false` to stop it.
- **Title state.** `title_state_history` records status, format, and whether the title is collected, checked every 10 minutes.
- **AniList and Steam.** `mention_snapshots` writes are mirrored in the same transaction. Stored snapshots and partial days are copied and reconciled daily. No history is imported from AniList. Live AniList chart requests are spaced 3 seconds apart.

`ts_metrics.public_access` and `allow_derived` override the source's terms. Hikka scores are set to `none` and `false`.

### Aggregates and read API

Migration `0023_ts_aggregates` adds `ts_aggregates`. After new collection, at most hourly, the worker recomputes 7 and 28 day windows for metrics that allow derived data. The last 8 stored days are recomputed to pick up revisions. Daily results are kept 90 days, then one per week (Sundays). Since migration `0025_compact_aggregates`, rows are keyed by series and only base results are stored; regional comparisons are computed from them on read. For an older date without a stored result, `/api/v1/regional` answers with the latest stored day of the preceding week.

Methodology version 1 (`timeseries/aggregates.py`): flows are summed with at least 90% of days present, counters are end minus start with a one-day boundary shift, gauges are averaged, ranks take the best place, and averages take the last value. Negative growth, jumps from zero, and suspect data are flagged and left out of shares and percentiles. Wikipedia is aggregated per franchise, so a shared article counts once.

- `GET /api/v1/series?title_id=&metric=&from=&to=` returns a title's series for 90 days by default and 366 at most. `full` access includes daily points; `aggregate` access includes only aggregates. Hidden metrics return 404.
- `GET /api/v1/regional?comparison=europe&window=28&day=&limit=` compares franchises present in every language of `europe` (de, it, pl), `ja-uk`, `ja-europe`, `uk-europe`, or `all`. Each needs 30 views per 28 days in every language, and at least 20 franchises are required. `region:europe` averages the language shares equally.

### Fallback franchise mapping

Titles without a direct Wikidata ID go through these steps in order: shared AniList ID candidates, stored season IDs, the AniList prequel chain (up to 8 hops), the source manga or novel, stored series IDs, and the matched Japanese Wikipedia article. The first step that yields exactly one franchise wins; conflicting or ambiguous results stop the chain. `wiki_mappings.method` records the step (`direct` or `none` otherwise). AniList relations are fetched in batches of 50, 3 seconds apart, under the shared cooldown. A direct ID replaces a fallback result. After remapping, aggregates are rebuilt over the whole history. The resolver no longer follows "based on" links to folklore or works from before 1800.

### Annict and aniSearch

Both write daily snapshots to the shared time series with `public_access = none` and no derived values. Matches are kept in `title_external_ids` under their own `mapping_source`, which public reads ignore. Request timing is persisted in `source_fetch_schedules`.

Both also use AniList's `idMal`, cached weekly in `title_external_ids` under `mapping_source = 'anilist_lookup'`. When it differs from the stored MAL ID, either may match as long as only one work results.

- **Annict** runs when `ANNICT_TOKEN` is set. `annict.watchers` and `annict.reviews` are read in GraphQL batches of 50. Unmatched titles are looked up weekly in the seasons around their own and matched by MAL or Shoboi ID. Each season is walked separately, and multi-page seasons are merged with a second walk ordered by watchers because Annict's paging is unstable. For titles still missing, the 500 newest works and up to 60 shortened native-title searches supply more candidates; only identifier matches are accepted.
- **aniSearch** runs when `ANISEARCH_ENABLED=true` (the default in `docker-compose.yml`), with or without `ANISEARCH_TOKEN`. `ratings` is fetched at most once per 24 h 15 min, `associated` weekly and `slugs` monthly. Only catalog titles are stored. HTTP 429 pauses all requests for at least a day. Other 4xx responses and unexpected formats disable the collector until the token changes or the row with `endpoint = '*'` is deleted.

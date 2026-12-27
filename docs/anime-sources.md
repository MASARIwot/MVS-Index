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

`TMDB_API_KEY` accepts a TMDB v3 API key or a v4 read access token. Each optional source is disabled when its key is empty. Add keys to the server's `.env`, which Docker Compose passes to both `api` and `worker`, and recreate those services during a normal deployment. Set `SUPPLEMENTAL_SOURCES_ENABLED=false` to stop all supplemental collection.

AnimeSchedule.net and TMDB are used under their free, non-commercial terms. Commercial use requires separate permission from those providers.

## Matching and priority

Migration `0017_additional_anime_sources` adds separate tables linked to the existing `titles.id`, which does not change.

Identifiers are matched through stored AniList identifiers. The collectors do not match titles by name. Conflicting mappings, ambiguous seasons, and season-specific identifiers shared by several local titles remain unresolved. The read-only admin endpoint `/api/v1/admin/sources` and the admin panel show collection status and unresolved mappings.

AniList values take priority. Missing metadata is filled from Anime News Network, then Wikidata, AnimeSchedule.net, and TVmaze. Each stored field records its source and collection time. The title page links displayed supplemental data to the relevant entry.

Scores from other providers keep their original scale. Popularity from each provider is stored as a separate series. Episodes are stored only when the provider publishes a broadcast time. AniList episodes take priority, followed by AnimeSchedule.net, Shoboi Calendar, and TVmaze. Shoboi reruns are excluded. TVmaze shows with several seasons are used only when the whole series belongs to one tracked title.

Posters use AniList first, then TMDB, then TVmaze. An AniList poster collected later replaces a fallback poster.

Supplemental company names are displayed as credits only. Administrators continue to control all company, studio, and ticker mappings.

## Japanese reference data

Migration `0019_japanese_anime_sources` adds `japanese_source_records`. The Media Arts Database collector combines the official SPARQL endpoint with the official downloadable datasets for TV series, TV specials, and animated films. SPARQL also supplies video-package series for OVAs and some other titles. Japanese Wikipedia content comes from the MediaWiki API.

These collectors first use Wikidata cross-references. Without a cross-reference, they accept only a unique exact title that agrees with the known format and, for Media Arts Database, the known year. Unmatched and ambiguous records are stored for review and are listed by `/api/v1/admin/sources`. Only matched records appear in `supplemental.japanese` of `/api/v1/titles/{id}` and on the title page. This data is displayed separately and does not replace AniList values.

If GitHub returns HTTP 403 or a rate-limit response for the datasets, the collector pauses dataset downloads and continues with SPARQL. Media Arts Database requests wait at least 3 seconds between responses. Japanese Wikipedia requests wait at least 1.5 seconds. Both send the application's identifying User-Agent and persist cooldowns after rate-limit responses.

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

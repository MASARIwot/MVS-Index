# Anime news sources

The worker collects original headlines, links, publisher names, and publication times. Collecting headlines requires no API key. Optional stored summaries are described in [news summaries](news-summaries.md). Anime News Network is checked every worker cycle; the additional sources are checked every 30 minutes, with at most 30 recent articles retained per fetch. The last attempt for each additional source is stored in `service_status`, so the interval persists across worker cycles and restarts.

Terms checked on 27 December 2026.

| Source | Feed | Permission to display headlines | Later summarization |
|---|---|---|---|
| Anime News Network | `https://www.animenewsnetwork.com/all/rss.xml?ann-edition=us` | Existing source. [Copyright policy](https://www.animenewsnetwork.com/copyright-policy). | Conditional, for `/news/` articles only. Rewrite in original words, credit and link to ANN, use other sources so ANN is not the majority, and include original content. |
| Yomimono | `https://yomimono.id/feed.xml` | [Story text is CC BY 4.0](https://yomimono.id/about). Credit Yomimono and link to the story. | Allowed for story text, with attribution, a license link, and an indication of changes. Images and quoted third-party material are excluded. |
| Anime Newswire | `https://animenewswire.com/feed/` | [Terms](https://animenewswire.com/terms-and-conditions/) allow sharing links and short quotations with clear attribution and a link to the original. | Not permitted. The terms do not grant summarization rights, and the publisher's robots.txt limits use to reference. |
| Cosmonauta Geek | `https://cosmonautageek.com/api/v1/?r=noticias` | [Open data](https://cosmonautageek.com/api/) is CC BY 4.0. Credit Cosmonauta Geek with a link. | Conditional. Only text supplied by the open-data news feed, with attribution, a license link, and an indication of changes. |

Yomimono publishes AI-assisted summaries of reporting by other outlets. The worker keeps only Yomimono RSS entries listed in its anime or manga sections. Anime Newswire is limited to anime announcements and production news. Its main feed is used because its robots.txt disallows category feeds. Cosmonauta Geek headlines remain in Portuguese.

Only Anime News Network article pages are read to find preview images. Images from the additional sources are not collected.

## Storage and display

Articles are duplicates when their links differ only by HTTP versus HTTPS, a leading `www.`, a trailing slash, a fragment, or tracking parameters. Articles published within three days are also duplicates when their normalized headlines are identical or when similar headlines describe the same subject. Different seasons, episodes, and numbered parts remain separate. The first stored article keeps its original headline and link. Existing database rows are not deleted; the news API hides duplicates when reading them.

Each source is fetched independently and committed separately. A failed source is rolled back and counted in the worker status, and the remaining sources continue.

The news API returns up to 50 articles and reserves some places for each source so that one publisher does not fill the entire list. Each article displays its publisher. Creative Commons articles also display and link to their license.

Each article shows a stored catalog poster when its headline, or otherwise its English summary, clearly names exactly one catalog franchise. The API returns it as `poster`. Other articles show a placeholder icon. The site does not display publisher images.

## Recording summarization permissions

`src/mvs_index/collection/anime_news_sources.py` is the central record. `summary_permission(source, url)` returns `allowed`, `conditional`, or `not_permitted`. Unknown sources return `not_permitted`. `GET /api/v1/anime-news` exposes the permission for each article and the conditions for each source. The summarizer checks these permissions and satisfies the applicable conditions before generating a summary. See [news summaries](news-summaries.md).

## Sources not added

- Okazu uses CC BY-NC-SA 3.0, which limits use to noncommercial purposes and requires adaptations to share the same license.
- AnimeClick.it uses CC BY-NC-ND 4.0, which limits use to noncommercial purposes and prohibits adaptations.
- Ani-Gamers requires prior permission to automatically read its RSS feed and repost content.

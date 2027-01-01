# Bilingual news summaries

After collecting news, the worker generates one short Ukrainian summary and one short English summary in a single OpenAI request. Both are stored in Postgres. Reading the API or opening the site never calls the model. On the homepage and news page, the first sentence of a summary is the linked headline and the rest is body text, limited to two lines on the homepage. The publisher credit and an AI label are always visible. For CC BY 4.0 articles, the original headline, license link, and change notice are in a disclosure beside the credit. For other sources they stay visible. Title pages keep the original headline visible.

## Permitted sources

- **Yomimono:** story text from its RSS feed under CC BY 4.0. Block quotations and image captions are removed.
- **Cosmonauta Geek:** only the `resumo` field from its open-data feed, and only when that feed declares CC BY 4.0. If the feed stops declaring this license, pending text from that source is discarded.
- **Anime News Network:** disabled by default. To enable it, set `NEWS_SUMMARY_ANN_ORIGINAL_CONTENT` on both the API and worker to at least 100 words of original editorial content written by the site owner. This text is displayed in the anime-news section. Only `/news/` articles are eligible, and ANN must be a minority of that section by article count and word count. The model is instructed to rewrite the news. ANN summaries are hidden if these conditions stop holding and are shown only on the news page.
- **Anime Newswire, Yahoo, and unknown sources:** never summarized.

The collector saves permitted feed text for new articles and for existing articles that are still in the current feed. Only articles published within the last seven days are summarized. Source text is removed after success or after the final failed attempt. Saved summaries are not regenerated when the model or prompt changes.

## Configuration

Set these in the server's `.env` file.

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | empty | Required to generate summaries. Without it, the site still shows headlines and any previously stored summaries. |
| `NEWS_SUMMARIES_ENABLED` | `true` | Set to `false` to stop generating summaries. |
| `NEWS_SUMMARY_MODEL` | `gpt-6-luna` | Model used only for summaries, independent of `OPENAI_MODEL`. |
| `NEWS_SUMMARY_DAILY_BUDGET_USD` | `0.10` | Maximum spending per UTC day. `0` disables generation. |
| `NEWS_SUMMARY_DAILY_REQUEST_LIMIT` | `100` | Maximum model requests per UTC day, including retries. |
| `NEWS_SUMMARY_MAX_ATTEMPTS` | `3` | Total attempts per article, from 1 to 5. |
| `NEWS_SUMMARY_BATCH_SIZE` | `5` | Maximum articles processed per worker cycle, from 1 to 20. |
| `NEWS_SUMMARY_INPUT_USD_PER_MILLION`, `NEWS_SUMMARY_OUTPUT_USD_PER_MILLION` | built-in | Prices required for a model without built-in pricing. Set both. |
| `NEWS_SUMMARY_ANN_ORIGINAL_CONTENT` | empty | Original editorial content required for optional ANN summaries. |

Built-in prices cover `gpt-6-luna`, `gpt-4o-mini`, and `gpt-4.1-mini`. An unknown model disables summary generation unless both prices are configured.

## Spending and retries

Before each request, the worker commits a reservation for the maximum input and output cost under a database lock. The response replaces this reservation with the cost calculated from reported token usage. If usage is unavailable, for example after a timeout or crash, the full reservation remains charged. A request that would exceed the daily budget is not sent.

Each request produces both languages and is limited to 400 output tokens. Failed attempts are retried after 5 minutes and then 15 minutes, up to the configured attempt limit. A request error stops summary generation for the rest of that worker cycle.

`news_summary_usage` records every request, its model, input tokens, output tokens, cost, and result. Deleting an article does not delete this ledger.

Migration `0018_bilingual_news_summaries` creates `news_summaries` and `news_summary_usage`.

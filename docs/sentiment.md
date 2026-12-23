# Headline sentiment

The worker scores stored ticker headlines and keeps the score with the news item. The API only reads stored scores. Opening a page does not call a model.

## Provider

Scoring goes through a provider interface. The live provider calls OpenAI chat completions and accepts only a JSON schema response: a `score` from -1 to 1 and a short `reason`. The prompt version and model name are stored with the score.

Headlines are untrusted input. The prompt treats the headline as data. The model has no tools.

## Missing key

`OPENAI_API_KEY` is optional. If it is empty, the worker and the public site keep working and stored headlines stay unscored. The process does not invent a key.

Use a separate OpenAI project key for MVS-Index. Do not reuse another product's key.

## Limits

`OPENAI_HEADLINE_LIMIT` caps how many unscored headlines one worker cycle sends to the model. Already scored items are left unchanged.

## Public page

When a stored score is present, the existing headline line also shows that value. An unscored headline keeps the previous line.

## Out of scope here

VPS deploy stays for a later issue. Facts, trends, and the demo journal are described in [analysis.md](analysis.md). The Yuko read routes are described in [telegram.md](telegram.md). The fan calendar is described in [calendar.md](calendar.md). Company cards are described in [companies.md](companies.md). Favorites are described in [favorites.md](favorites.md).

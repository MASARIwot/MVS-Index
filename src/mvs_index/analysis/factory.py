from mvs_index.analysis.disabled import DisabledSentimentProvider
from mvs_index.analysis.http import HttpxAuthorizedJsonPoster
from mvs_index.analysis.openai_sentiment import OpenAiSentimentProvider
from mvs_index.analysis.scorer import HeadlineSentimentScorer
from mvs_index.analysis.sentiment import SentimentProvider
from mvs_index.settings import Settings


def live_sentiment_provider(settings: Settings) -> SentimentProvider:
    """Wire OpenAI when a key is present. An empty key leaves scoring disabled."""
    key = settings.openai_api_key.strip()
    if not key:
        return DisabledSentimentProvider()
    return OpenAiSentimentProvider(
        HttpxAuthorizedJsonPoster(key),
        model=settings.openai_model,
    )


def live_sentiment_scorer(settings: Settings) -> HeadlineSentimentScorer:
    return HeadlineSentimentScorer(
        live_sentiment_provider(settings),
        headline_limit=settings.openai_headline_limit,
    )

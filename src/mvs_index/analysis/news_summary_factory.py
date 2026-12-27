import logging

from mvs_index.analysis.http import HttpxAuthorizedJsonPoster
from mvs_index.analysis.news_summarizer import KNOWN_PRICES, OpenAiNewsSummarizer, TokenPrices
from mvs_index.analysis.news_summary_job import NewsSummaryJob, SummaryLimits
from mvs_index.settings import Settings

logger = logging.getLogger(__name__)


def live_news_summary_job(settings: Settings) -> NewsSummaryJob:
    key = settings.openai_api_key.strip()
    if not settings.news_summaries_enabled or not key:
        return NewsSummaryJob(None)

    model = settings.news_summary_model.strip()
    incoming = settings.news_summary_input_usd_per_million
    outgoing = settings.news_summary_output_usd_per_million
    prices: TokenPrices | None
    if incoming is not None and outgoing is not None:
        prices = TokenPrices(incoming, outgoing)
        known = KNOWN_PRICES.get(model)
        if known is not None:
            prices = TokenPrices(max(known.input, incoming), max(known.output, outgoing))
    elif incoming is None and outgoing is None:
        prices = KNOWN_PRICES.get(model)
    else:
        prices = None
    if prices is None:
        logger.warning("news summaries disabled: model pricing is not configured")
        return NewsSummaryJob(None)

    budget = int(settings.news_summary_daily_budget_usd * 1_000_000_000)
    return NewsSummaryJob(
        OpenAiNewsSummarizer(HttpxAuthorizedJsonPoster(key), model, prices),
        SummaryLimits(
            daily_budget_nano=budget,
            daily_requests=settings.news_summary_daily_request_limit,
            max_attempts=settings.news_summary_max_attempts,
            batch_size=settings.news_summary_batch_size,
        ),
        ann_original_content=settings.news_summary_ann_original_content.strip(),
    )

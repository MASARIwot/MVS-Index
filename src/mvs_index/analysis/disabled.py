from mvs_index.analysis.sentiment import PROMPT_VERSION, HeadlineSentiment, SentimentPayloadError


class DisabledSentimentProvider:
    """Used when no model API key is configured. Headlines stay unscored."""

    name = "disabled"
    model = ""
    prompt_version = PROMPT_VERSION
    enabled = False

    async def score(self, headline: str, symbol: str) -> HeadlineSentiment:
        del headline, symbol
        raise SentimentPayloadError("sentiment scoring is disabled")

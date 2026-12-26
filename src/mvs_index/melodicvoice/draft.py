"""Validated plain-text input for one MelodicVoice story."""

from __future__ import annotations

from dataclasses import dataclass

MAX_TITLE_LENGTH = 200
MAX_BODY_LENGTH = 20000

STATUS_DRAFT = "draft"
STATUS_PUBLISHED = "published"


class StoryError(ValueError):
    """Raised when a story write cannot be stored as requested."""


class StoryNotFound(StoryError):
    """Raised when a story id is not stored."""


def _plain_text(value: str, *, empty_message: str, long_message: str, limit: int) -> str:
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise StoryError(empty_message)
    if len(text) > limit:
        raise StoryError(long_message)
    if "<" in text or ">" in text:
        raise StoryError("Story text must be plain text")
    return text


@dataclass(frozen=True)
class StoryDraft:
    title: str
    body: str

    @classmethod
    def from_fields(cls, *, title: str, body: str) -> StoryDraft:
        return cls(
            title=_plain_text(
                title,
                empty_message="Title is required",
                long_message="Title is too long",
                limit=MAX_TITLE_LENGTH,
            ),
            body=_plain_text(
                body,
                empty_message="Body is required",
                long_message="Body is too long",
                limit=MAX_BODY_LENGTH,
            ),
        )

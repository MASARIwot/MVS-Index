"""Public and admin payloads for stored MelodicVoice stories."""

from __future__ import annotations

from mvs_index.melodicvoice.store import StoredStory


def public_story_summary(story: StoredStory) -> dict[str, object]:
    return {
        "id": story.id,
        "title": story.title,
        "published_at": story.published_at.isoformat() if story.published_at else None,
    }


def public_story_payload(story: StoredStory) -> dict[str, object]:
    payload = public_story_summary(story)
    payload["body"] = story.body
    return payload


def admin_story_payload(story: StoredStory) -> dict[str, object]:
    return {
        "id": story.id,
        "title": story.title,
        "body": story.body,
        "status": story.status,
        "published_at": story.published_at.isoformat() if story.published_at else None,
        "created_at": story.created_at.isoformat(),
        "updated_at": story.updated_at.isoformat(),
    }

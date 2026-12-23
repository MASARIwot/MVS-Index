"""JSON payloads for company cards and admin mappings."""

from __future__ import annotations

from mvs_index.companies.store import (
    CompanyCard,
    LinkedStudio,
    LinkedTitle,
    StoredStudioLink,
    StoredTitleLink,
)
from mvs_index.db.models import Studio, Title


def linked_title_payload(title: LinkedTitle) -> dict[str, object]:
    return {
        "id": title.id,
        "kind": title.kind,
        "name_en": title.name_en,
        "name_uk": title.name_uk,
    }


def linked_studio_payload(studio: LinkedStudio) -> dict[str, object]:
    return {
        "id": studio.id,
        "name_en": studio.name_en,
        "name_uk": studio.name_uk,
    }


def company_card_payload(card: CompanyCard) -> dict[str, object]:
    return {
        "symbol": card.symbol,
        "name_en": card.name_en,
        "name_uk": card.name_uk,
        "titles": [linked_title_payload(title) for title in card.titles],
        "studios": [linked_studio_payload(studio) for studio in card.studios],
    }


def catalog_title_payload(title: Title) -> dict[str, object]:
    return {
        "id": title.id,
        "kind": title.kind,
        "name_en": title.name_en,
        "name_uk": title.name_uk,
        "external_id": title.external_id,
    }


def catalog_studio_payload(studio: Studio) -> dict[str, object]:
    return {
        "id": studio.id,
        "name_en": studio.name_en,
        "name_uk": studio.name_uk,
    }


def title_link_payload(link: StoredTitleLink) -> dict[str, object]:
    return {
        "id": link.id,
        "title_id": link.title_id,
        "kind": link.kind,
        "name_en": link.name_en,
        "name_uk": link.name_uk,
        "symbol": link.symbol,
    }


def studio_link_payload(link: StoredStudioLink) -> dict[str, object]:
    return {
        "id": link.id,
        "studio_id": link.studio_id,
        "name_en": link.name_en,
        "name_uk": link.name_uk,
        "symbol": link.symbol,
    }

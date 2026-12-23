"""JSON payloads for the public favorites catalog the browser reads."""

from __future__ import annotations

from mvs_index.favorites.lookup import FavoriteCatalog, FavoriteItem, LinkedCompany


def linked_company_payload(company: LinkedCompany) -> dict[str, object]:
    return {
        "symbol": company.symbol,
        "name_en": company.name_en,
        "name_uk": company.name_uk,
    }


def favorite_item_payload(item: FavoriteItem) -> dict[str, object]:
    return {
        "id": item.id,
        "name_en": item.name_en,
        "name_uk": item.name_uk,
        "companies": [linked_company_payload(company) for company in item.companies],
    }


def favorite_catalog_payload(catalog: FavoriteCatalog) -> dict[str, object]:
    return {
        "studios": [favorite_item_payload(item) for item in catalog.studios],
        "games": [favorite_item_payload(item) for item in catalog.games],
    }

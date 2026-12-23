from pathlib import Path

import pytest

from mvs_index.companies.draft import (
    CompanyError,
    StudioDraft,
    StudioLinkDraft,
    TitleDraft,
    TitleLinkDraft,
)
from mvs_index.companies.kinds import ANIME, GAME, TITLE_KINDS
from mvs_index.companies.payloads import company_card_payload
from mvs_index.companies.store import CompanyCard, LinkedStudio, LinkedTitle

ROOT = Path(__file__).resolve().parents[2]


def test_allowed_title_kinds() -> None:
    assert TITLE_KINDS == (ANIME, GAME)


def test_title_draft_fills_ukrainian_name_from_english() -> None:
    draft = TitleDraft.from_fields(kind="anime", name_en="  Example Anime  ")
    assert draft.name_en == "Example Anime"
    assert draft.name_uk == "Example Anime"
    assert draft.external_id is None


def test_drafts_reject_blank_names_and_unknown_kind() -> None:
    with pytest.raises(CompanyError, match="Unknown title kind"):
        TitleDraft.from_fields(kind="manga", name_en="Not allowed")
    with pytest.raises(CompanyError, match="Title is required"):
        TitleDraft.from_fields(kind="game", name_en="   ")
    with pytest.raises(CompanyError, match="Studio is required"):
        StudioDraft.from_fields(name_en="")
    with pytest.raises(CompanyError, match="Ticker symbol is required"):
        TitleLinkDraft.from_fields(title_id=1, symbol="  ")
    with pytest.raises(CompanyError, match="Studio is invalid"):
        StudioLinkDraft.from_fields(studio_id=0, symbol="7974.T")


def test_empty_company_card_payload_has_no_invented_links() -> None:
    payload = company_card_payload(CompanyCard(symbol="NFLX", name_en="Netflix", name_uk="Netflix"))
    assert payload["symbol"] == "NFLX"
    assert payload["titles"] == []
    assert payload["studios"] == []


def test_mapped_company_card_payload_lists_stored_links() -> None:
    payload = company_card_payload(
        CompanyCard(
            symbol="7974.T",
            name_en="Nintendo",
            name_uk="Nintendo",
            titles=(
                LinkedTitle(id=3, kind=GAME, name_en="Example Game", name_uk="Приклад гри"),
            ),
            studios=(LinkedStudio(id=8, name_en="Example Studio", name_uk="Приклад студії"),),
        )
    )
    assert payload["titles"][0]["name_en"] == "Example Game"
    assert payload["studios"][0]["name_en"] == "Example Studio"


def test_public_page_lists_company_cards_without_invented_titles() -> None:
    html = (ROOT / "src/mvs_index/site/public/index.html").read_text()
    script = (ROOT / "src/mvs_index/site/public/app.js").read_text()
    admin = (ROOT / "src/mvs_index/site/admin/index.html").read_text()
    assert 'href="/prices"' in html
    assert "readJson(`/api/v1/companies/${encodeURIComponent(symbol)}`" in script
    assert "Прив’язаних тайтлів і студій ще немає." in script
    assert 'id="company-panel"' in admin
    nginx = (ROOT / "nginx/nginx.conf").read_text()
    assert "location ^~ /admin" in nginx
    assert "return 404;" in nginx

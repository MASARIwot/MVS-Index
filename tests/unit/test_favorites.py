from pathlib import Path

from mvs_index.favorites.kinds import FAVORITE_KINDS, GAME_KIND, STUDIO, is_markable_title
from mvs_index.favorites.lookup import FavoriteCatalog, FavoriteItem, FavoriteLookup, LinkedCompany
from mvs_index.favorites.payloads import favorite_catalog_payload
from mvs_index.favorites.selection import FavoriteSelection

ROOT = Path(__file__).resolve().parents[2]

NINTENDO = LinkedCompany(symbol="7974.T", name_en="Nintendo", name_uk="Nintendo")
SONY = LinkedCompany(symbol="6758.T", name_en="Sony Group", name_uk="Sony Group")


def _catalog() -> FavoriteCatalog:
    return FavoriteCatalog(
        studios=(
            FavoriteItem(
                id=8,
                name_en="Mapped Studio",
                name_uk="Mapped Studio",
                companies=(NINTENDO,),
            ),
            FavoriteItem(id=9, name_en="Unmapped Studio", name_uk="Unmapped Studio"),
        ),
        games=(
            FavoriteItem(
                id=3,
                name_en="Mapped Game",
                name_uk="Mapped Game",
                companies=(SONY, NINTENDO),
            ),
            FavoriteItem(id=4, name_en="Unmapped Game", name_uk="Unmapped Game"),
        ),
    )


def test_favorite_kinds_are_studios_and_games() -> None:
    assert FAVORITE_KINDS == (STUDIO, GAME_KIND)
    assert is_markable_title("game")
    assert not is_markable_title("anime")


def test_selection_keeps_unique_positive_ids() -> None:
    selection = FavoriteSelection.from_ids(
        studio_ids=[8, 8, 0, -1, "9", True, 9],
        game_ids=[3, None, 3, 4],
    )
    assert selection.studio_ids == (8, 9)
    assert selection.game_ids == (3, 4)


def test_selection_drops_ids_that_are_not_in_the_catalog() -> None:
    catalog = _catalog()
    kept = FavoriteSelection.from_ids(studio_ids=[8, 99], game_ids=[4, 12]).keep_known(
        studio_ids=catalog.studio_ids(),
        game_ids=catalog.game_ids(),
    )
    assert kept.studio_ids == (8,)
    assert kept.game_ids == (4,)


def test_lookup_returns_mapped_companies_without_duplicates() -> None:
    companies = FavoriteLookup().companies_for(
        _catalog(),
        FavoriteSelection.from_ids(studio_ids=[8], game_ids=[3]),
    )
    assert [company.symbol for company in companies] == ["6758.T", "7974.T"]
    assert companies[1].name_en == "Nintendo"


def test_lookup_stays_empty_when_nothing_is_mapped_or_selected() -> None:
    lookup = FavoriteLookup()
    catalog = _catalog()
    assert lookup.companies_for(catalog, FavoriteSelection()) == ()
    unmapped = FavoriteSelection.from_ids(studio_ids=[9], game_ids=[4])
    assert lookup.companies_for(catalog, unmapped) == ()
    assert lookup.companies_for(FavoriteCatalog(), FavoriteSelection.from_ids(studio_ids=[8])) == ()


def test_empty_catalog_payload_invents_no_studios_games_or_links() -> None:
    payload = favorite_catalog_payload(FavoriteCatalog())
    assert payload == {"studios": [], "games": []}


def test_mapped_catalog_payload_lists_stored_companies_only() -> None:
    payload = favorite_catalog_payload(_catalog())
    assert payload["studios"][0]["companies"][0]["symbol"] == "7974.T"
    assert payload["studios"][1]["companies"] == []
    assert [company["symbol"] for company in payload["games"][0]["companies"]] == ["6758.T", "7974.T"]
    assert payload["games"][1]["companies"] == []


def test_public_page_keeps_favorites_in_the_browser() -> None:
    html = (ROOT / "src/mvs_index/site/public/index.html").read_text()
    script = (ROOT / "src/mvs_index/site/public/app.js").read_text()
    favorites = (ROOT / "src/mvs_index/site/public/favorites.js").read_text()
    assert 'href="/favorites"' in html
    assert 'src="/favorites.js"' in html
    assert 'studios.id = "favorite-studios"' in script
    assert 'games.id = "favorite-games"' in script
    assert 'companies.id = "favorite-companies"' in script
    assert 'readJson("/api/v1/favorites")' in script
    assert "mvs-index.favorites" in favorites
    assert "localStorage" in favorites
    assert "Пов’язаних компаній ще немає." in favorites
    nginx = (ROOT / "nginx/nginx.conf").read_text()
    assert "location ^~ /admin" in nginx
    assert "return 404;" in nginx

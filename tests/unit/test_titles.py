from pathlib import Path

from mvs_index.analysis.titles import headline_contains_title, title_names_for_headline

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "src/mvs_index/site/public"


def test_headline_match_uses_stored_title_text_only() -> None:
    assert headline_contains_title("Firefly Wedding Anime Gets 2nd Season", "Firefly Wedding")
    assert headline_contains_title("A Firefly Wedding note", "firefly wedding")
    assert not headline_contains_title("Unrelated headline about a wedding", "Firefly Wedding")
    assert not headline_contains_title("Air TV Anime announced", "Air")
    assert title_names_for_headline("Black Clover", "Black Clover") == ["Black Clover"]
    assert title_names_for_headline("Black Clover", "Чорна конюшина") == [
        "Black Clover",
        "Чорна конюшина",
    ]


def test_home_shows_popularity_top_and_title_pages() -> None:
    script = (PUBLIC / "app.js").read_text()
    css = (PUBLIC / "styles.css").read_text()

    assert "Топ популярності" in script
    assert "Збережена популярність AniList" in script
    assert "не весь каталог" in script
    assert "popularityTopPosters" in script
    assert "renderPopularityTop" in script
    assert "Постери збережених аніме-тайтлів AniList." not in script
    assert "/titles/" in script
    assert "renderTitlePage" in script
    assert "Тайтл не знайдено" in script
    assert "Збереженої популярності ще немає." in script
    assert "Збереженого тренду ще немає." in script
    assert "Збереженої історії ще немає." in script
    assert "Збережених дат календаря для цього тайтла ще немає." in script
    assert "Збережених аніме-новин із цією назвою ще немає." in script
    assert "poster-rank" in script
    assert "poster-rank" in css
    assert "poster-link" in css
    assert "title-page-board" in css
    assert "graphql.anilist.co" not in script
    assert "storedTitleRecordKey" in script
    assert "byName.get(item.title)" not in script
    assert "rememberTitleId" not in script
    assert "posterById" in script
    assert 'cardNode.setAttribute("aria-label", title)' not in script
    assert 'labelParts.join(", ")' in script

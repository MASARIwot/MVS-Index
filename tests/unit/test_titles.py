import shutil
import subprocess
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
    html = (PUBLIC / "index.html").read_text()
    title_page = (PUBLIC / "title-page.js").read_text()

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
    assert "Збережених дат календаря для цього тайтла ще немає." not in script
    assert "Збережених аніме-новин із цією назвою ще немає." not in script
    assert "Збережених подій для цього тайтла ще немає." in script
    assert "paintTitleChart" in script
    assert "renderTitleFeed" in script
    assert 'state.titleMetric = "popularity"' in script
    assert "titleShowsCompany" in script
    assert "poster-rank" in script
    assert "poster-rank" in css
    assert "poster-link" in css
    assert "title-page-board" in css
    assert "title-page-chart" in css
    assert "title-page-feed" in script
    assert 'src="/title-page.js"' in html
    assert "graphql.anilist.co" not in script
    assert "graphql.anilist.co" not in title_page
    assert "storedTitleRecordKey" in script
    assert "byName.get(item.title)" not in script
    assert "rememberTitleId" not in script
    assert "posterById" in script
    assert 'cardNode.setAttribute("aria-label", title)' not in script
    assert 'labelParts.join(", ")' in script
    assert "Шкала популярності в межах збережених значень цього тайтла і не від нуля." in title_page
    assert "Збережено 1 день. Лінію зміни ще не можна намалювати." in title_page
    assert "spanGaps: false" in script
    assert "points: showPoints ? { show: true, size: 7 } : undefined" not in script
    assert "Гравці Steam" in title_page
    assert "titleChartMetric" in script


def test_title_page_helpers_cover_stored_history_and_feed() -> None:
    node = shutil.which("node")
    assert node, "node is required to check title page helpers"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/title_page_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "title page helpers ok" in result.stdout

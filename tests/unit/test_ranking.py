import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "src/mvs_index/site/public"


def test_public_ranking_page_uses_stored_snapshots_only() -> None:
    html = (PUBLIC / "index.html").read_text()
    demo = (PUBLIC / "demo/index.html").read_text()
    script = (PUBLIC / "app.js").read_text()
    ranking = (PUBLIC / "ranking-page.js").read_text()
    css = (PUBLIC / "styles.css").read_text()

    assert 'href="/ranking"' in html
    assert 'href="/demo/ranking"' in demo
    assert "Рейтинг" in html
    assert "Рейтинг" in demo
    assert 'data-nav="ranking"' in html
    assert 'src="/ranking-page.js"' in html
    assert 'src="/ranking-page.js"' in demo
    assert "Рейтинг аніме" in script
    assert "renderRanking" in script
    assert 'sitePath("/ranking")' in script
    assert 'readJson("/api/v1/mentions")' in script
    assert 'readJson("/api/v1/mentions/history"' in script
    assert "graphql.anilist.co" not in script
    assert "graphql.anilist.co" not in ranking
    assert "seasonYear" not in ranking
    assert "averageScore" not in ranking
    assert "episode" not in ranking.lower()
    assert "рік" not in ranking.lower()
    assert "Місце серед" in ranking
    assert "не весь каталог AniList" in ranking
    assert "Збережено 1 день. Лінію зміни ще не можна намалювати." in ranking
    assert "Пропущені дні не домальовуються." in ranking
    assert "Оберіть до 5 збережених тайтлів" in ranking
    assert "COMPARE_LIMIT" in ranking
    assert "ranking-page" in css
    assert "ranking-board" not in css
    assert "market-companies" in script
    assert 'board("prices-board")' not in script
    assert 'board("ranking-board")' not in script
    assert "repeat(6, minmax(0, 1fr))" in css
    assert "ignasi_pattern_s.png" in css
    assert "#222262" in css
    assert "Marck Script" in css
    assert "Scada" in css
    prices = script.split("async function renderPrices", 1)[1].split("async function renderCompany", 1)[0]
    assert "/api/v1/index" in prices
    assert "/api/v1/prices" in prices
    assert "Рейтинг аніме" not in prices
    ranking_render = script.split("async function renderRanking", 1)[1].split("async function renderMissing", 1)[0]
    assert "/api/v1/prices" not in ranking_render
    assert "/api/v1/index" not in ranking_render
    assert "/api/v1/facts" not in ranking_render
    assert "/api/v1/demo" not in ranking_render
    assert "year-filter" not in ranking_render
    assert "Усі роки" not in ranking_render
    assert "episode" not in ranking_render.lower()
    assert "усі роки" not in script.lower()


def test_ranking_page_helpers_cover_stored_rank_and_compare() -> None:
    node = shutil.which("node")
    assert node, "node is required to check ranking page helpers"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/ranking_page_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "ranking page helpers ok" in result.stdout

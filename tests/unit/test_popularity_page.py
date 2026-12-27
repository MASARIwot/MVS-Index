import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "src/mvs_index/site/public"


def test_popularity_page_is_linked_and_uses_its_own_endpoint() -> None:
    html = (PUBLIC / "index.html").read_text()
    app = (PUBLIC / "app.js").read_text()
    script = (PUBLIC / "popularity-page.js").read_text()

    assert 'href="/popularity"' in html
    assert 'src="/popularity-page.js"' in html
    assert 'href="/popularity-page.css"' in html
    assert 'clean === "/popularity"' in app
    ranking = app.split("async function renderRanking", 1)[1].split(
        "async function renderMissing", 1
    )[0]
    assert 'sitePath("/popularity")' in ranking
    assert "/api/v1/popularity" in script
    assert "graphql.anilist.co" not in script
    assert "/api/v1/prices" not in script
    assert "/api/v1/index" not in script


def test_popularity_chart_preserves_gaps_and_zero_values() -> None:
    node = shutil.which("node")
    assert node, "node is required to check popularity page helpers"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/popularity_page_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "popularity page helpers ok" in result.stdout

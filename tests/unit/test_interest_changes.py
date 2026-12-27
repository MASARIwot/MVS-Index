import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "src/mvs_index/site/public"


def test_interest_changes_compare_stored_endpoints() -> None:
    node = shutil.which("node")
    assert node, "node is required to check interest change calculations"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/interest_changes_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "interest changes ok" in result.stdout


def test_interest_changes_are_loaded_on_both_homepages() -> None:
    for page in (PUBLIC / "index.html", PUBLIC / "demo/index.html"):
        html = page.read_text()
        assert 'href="/interest-changes.css"' in html
        model = html.index('src="/interest-changes-model.js"')
        view = html.index('src="/interest-changes.js"')
        app = html.index('src="/app.js"')
        assert model < view < app

    script = (PUBLIC / "app.js").read_text()
    home = script.split("async function renderToday(view)", 1)[1].split(
        "function reloadInterestHistory", 1
    )[0]
    assert home.index("view.append(layout.wrap)") < home.index("view.append(interestChanges.root)")
    assert "new window.MvsInterest.InterestChangesPreview" in home
    assert "new window.MvsInterest.InterestChangesView" not in home
    assert 'sitePath("/interest")' in home
    assert 'clean === `${BASE}/interest`' in script
    assert "new window.MvsInterest.InterestChangesView" in script.split(
        "async function renderInterestPage", 1
    )[1].split("function renderIndexSummary", 1)[0]
    for name in ("interest-changes.js", "interest-changes-model.js"):
        content = (PUBLIC / name).read_text()
        assert "прогноз" not in content.lower()
        assert "graphql.anilist.co" not in content

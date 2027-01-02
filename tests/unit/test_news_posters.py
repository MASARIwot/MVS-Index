import json
import shutil
import subprocess
from pathlib import Path

from mvs_index.analysis.news_posters import CatalogTitle, NewsPosterMatcher

CATALOG = [
    "Attack on Titan",
    "Attack on Titan Season 2",
    "Blue Box Season 2",
    "Death Note",
    "Charisma",
    "Overgeared",
    "Demon Slayer: Kimetsu no Yaiba",
    "MONOGATARI Series: OFF & MONSTER Season - Yoimonogatari: Mayoi Snail",
    "MONOGATARI Series: OFF & MONSTER Season Wazamonogatari: Karen Ogre",
]
MATCHER = NewsPosterMatcher(
    CatalogTitle(index, name, f"/posters/{index + 1}.jpg") for index, name in enumerate(CATALOG)
)


def matched(headline: str, summary: str = "") -> str | None:
    title = MATCHER.match(headline, summary)
    return title.name if title else None


def test_matches_one_named_franchise() -> None:
    assert matched("Blue Box Season 2 ‒ Episode 12") == "Blue Box Season 2"
    assert matched("Blue Box's New Visual") == "Blue Box Season 2"
    assert matched("Attack on Titan Returns") == "Attack on Titan"
    assert matched("Attack on Titan's 2nd Season Returns") == "Attack on Titan Season 2"
    assert matched("Demon Slayer Film Announced") == "Demon Slayer: Kimetsu no Yaiba"
    assert matched("Anunciam Yoimonogatari: Mayoi Snail") == CATALOG[7]
    assert matched("Nova temporada", "The anime Overgeared returns.") == "Overgeared"


def test_skips_weak_or_ambiguous_matches() -> None:
    assert matched("Death Note and Blue Box Crossover") is None
    assert matched("Charisma Wins Award") is None
    assert matched("A hero who is overgeared") is None
    assert matched("Death Notebooks Revealed") is None
    assert matched("Voice Actor Announces Marriage") is None
    bare = NewsPosterMatcher([CatalogTitle(1, "Death Note", None)])
    assert bare.match("Death Note Returns") is None
    shared = NewsPosterMatcher(
        [
            CatalogTitle(1, "Shared Name Here", "/posters/1.jpg"),
            CatalogTitle(3, "Third Franchise - Shared: Name Here", "/posters/3.jpg"),
        ]
    )
    assert shared.match("Shared Name Here Returns") is None


def test_first_sentence_becomes_the_headline() -> None:
    script = (Path(__file__).parents[2] / "src/mvs_index/site/public/app.js").read_text()
    code = script[script.index("const NEWS_ABBREVIATION") : script.index("function newsThumbnail(")]
    cases = [
        "Dr. Stone returns Sept. 5. Fans cheer.",
        "Вийшов «Фільм 2.» Далі текст.",
        "The *Show* ends.",
        "It ends in Sept. Fans cheer.",
    ]
    node = shutil.which("node")
    assert node
    program = f"{code}\nconsole.log(JSON.stringify({json.dumps(cases)}.map(splitNewsSummary)));"
    result = subprocess.run([node, "-e", program], capture_output=True, text=True, check=True)
    assert [(part["lead"], part["rest"]) for part in json.loads(result.stdout)] == [
        ("Dr. Stone returns Sept. 5.", "Fans cheer."),
        ("Вийшов «Фільм 2.»", "Далі текст."),
        ("The Show ends.", ""),
        ("It ends in Sept.", "Fans cheer."),
    ]

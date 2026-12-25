from pathlib import Path

import pytest

from mvs_index.melodicvoice.draft import StoryDraft, StoryError

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "src/mvs_index/site/public"
ADMIN = ROOT / "src/mvs_index/site/admin"


def test_story_draft_keeps_plain_text_and_rejects_html() -> None:
    draft = StoryDraft.from_fields(
        title="  Studio note  ",
        body="First paragraph.\n\nSecond paragraph.",
    )
    assert draft.title == "Studio note"
    assert draft.body == "First paragraph.\n\nSecond paragraph."

    with pytest.raises(StoryError, match="Title is required"):
        StoryDraft.from_fields(title="   ", body="Body")
    with pytest.raises(StoryError, match="Body is required"):
        StoryDraft.from_fields(title="Title", body="\n")
    with pytest.raises(StoryError, match="plain text"):
        StoryDraft.from_fields(title="Title", body="Hello <b>world</b>")
    with pytest.raises(StoryError, match="plain text"):
        StoryDraft.from_fields(title="Title > other", body="Body")


def test_public_screens_keep_melodicvoice_separate_from_anime_headlines() -> None:
    script = (PUBLIC / "app.js").read_text()
    css = (PUBLIC / "styles.css").read_text()
    admin_html = (ADMIN / "index.html").read_text()
    admin_js = (ADMIN / "admin.js").read_text()
    nginx = (ROOT / "nginx/nginx.conf").read_text()

    assert "MelodicVoice news" in script
    assert "Опублікованих новин MelodicVoice ще немає." in script
    assert 'readJson("/api/v1/melodicvoice")' in script
    assert "/melodicvoice/" in script
    assert "renderMelodicVoiceStory" in script
    assert "до новин MelodicVoice" in script
    assert 'newsLink("melodicvoice", "усі новини MelodicVoice")' in script
    assert 'newsLink("melodicvoice", "до новин MelodicVoice")' in script
    assert 'newsLink("anime", "усі аніме-новини")' in script
    assert 'newsLink("popularity", "уся популярність")' in script
    assert "applyNewsTabFromLocation()" in script
    assert 'new URLSearchParams(location.search).get("tab")' in script
    assert 'state.newsTab = tab && NEWS_TABS.includes(tab) ? tab : "melodicvoice"' in script
    assert "target.dataset.newsTab" in script
    assert "window.history.replaceState" in script
    assert "history.replaceState" not in script.replace("window.history.replaceState", "")
    assert "`${url.pathname}${url.search}`" in script
    assert "Anime News Network" in script
    assert "news-banner" in script
    assert "melodicvoice-story" in css
    assert "melodicvoice-body" in css
    assert "ignasi_pattern_s.png" in css
    assert "#222262" in css
    assert "Marck Script" in css
    assert "Scada" in css
    assert 'id="story-panel"' in admin_html
    assert "/api/v1/admin/melodicvoice" in admin_js
    assert "location ^~ /admin" in nginx
    assert "return 404;" in nginx

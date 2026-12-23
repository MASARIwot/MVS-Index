from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "src/mvs_index/site/public/demo"


def test_demo_screens_stay_separate_from_the_current_page() -> None:
    current = (ROOT / "src/mvs_index/site/public/index.html").read_text()
    html = (DEMO / "index.html").read_text()
    script = (DEMO / "demo.js").read_text()
    css = (DEMO / "demo.css").read_text()
    nginx = (ROOT / "nginx/nginx.conf").read_text()

    assert 'href="/demo/"' in current
    assert 'id="tickers"' in current
    assert "Тайтли" in html
    assert "Ціни" in html
    assert "Новини" in html
    assert "Календар" in html
    assert "Обране" in html
    assert 'data-nav="today"' in html
    assert 'demoPath("/prices")' in script
    assert "/companies/" in script
    assert 'readJson("/api/v1/mentions")' in script
    assert 'readJson("/api/v1/trends")' in script
    assert 'readJson("/api/v1/news")' in script
    assert 'readJson("/api/v1/anime-news")' in script
    assert "graphql.anilist.co" in script
    assert "poster-grid" in css
    assert "overflow-wrap: break-word" in css
    assert "text-wrap: pretty" in css
    assert "line-clamp: 4" in css
    assert "Немає постера" in script
    assert "Аніме-новини" in script
    assert "Не вдалося отримати аніме-новини." in script
    assert "Anime News Network" in script
    assert "appendAnimeHeadline" in script
    assert "news-banner" in script
    assert "news-banner" in css
    assert "news-banner-dot" in script
    assert "news-banner-shade" in css
    assert "prefers-reduced-motion" in script
    assert "Наступна новина" in script
    assert "Попередня новина" in script
    assert "Назад" not in script
    assert "Далі" not in script
    assert "Пошук" in script
    assert "Введіть назву тайтла або заголовок новини." in script
    assert "Серед збережених тайтлів і новин нічого не знайдено." in script
    assert "renderTitleSearch" in script
    assert "title-search-posters" in script
    assert "title-search-posters" in css
    assert "title-search-state" in css
    assert "namedStoredPoster" in script
    assert "Немає зображення" in script
    assert "Наступні заголовки з Anime News Network." in script
    assert "TITLE_TREND_PREVIEW" in script
    assert "AniList popularity" in script
    assert "minmax(0, 1.4fr)" not in css
    assert "Останні заголовки вже показані в банері." in script
    assert "Прогноз трендів" in script
    assert "не сигнал купувати" in script
    assert "прогноз аніме-тренду скласти не можна" in script
    assert "titleHistoryCanPredict" in script
    assert "rangeCrossesYears" in script
    assert "year: includeYear" in script
    assert "sentiment_score" in script
    assert 'readJson("/api/v1/demo")' in script
    assert 'readJson("/api/v1/feed")' in script
    assert "title-board" in script
    assert "company-board" in script
    assert "ignasi_pattern_s.png" in css
    assert "#222262" in css
    assert "Marck Script" in css
    assert "Scada" in css
    assert "min-height: 44px" in css
    assert "920px" not in css
    assert "minmax(260px, 300px)" in css
    assert "location ^~ /demo/" in nginx
    assert "try_files $uri $uri/ /index.html;" in nginx

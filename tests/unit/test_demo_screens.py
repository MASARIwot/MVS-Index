from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "src/mvs_index/site/public"
DEMO = PUBLIC / "demo"


def test_demo_screens_stay_available_under_demo() -> None:
    html = (DEMO / "index.html").read_text()
    script = (PUBLIC / "app.js").read_text()
    css = (PUBLIC / "styles.css").read_text()
    nginx = (ROOT / "nginx/nginx.conf").read_text()

    assert 'href="/demo/"' in html
    assert 'href="/demo/prices"' in html
    assert 'href="/demo/ranking"' in html
    assert "Тайтли" in html
    assert "Рейтинг" in html
    assert "Аніме Індекс" in html
    assert "Новини" in html
    assert "Календар" in html
    assert "Обране" in html
    assert 'data-nav="today"' in html
    assert 'src="/app.js"' in html
    assert 'src="/title-page.js"' in html
    assert 'src="/ranking-page.js"' in html
    assert 'src="/calendar-week.js"' in html
    assert 'sitePath("/prices")' in script
    assert "/companies/" in script
    assert 'readJson("/api/v1/mentions")' in script
    assert 'readJson("/api/v1/trends")' in script
    assert 'readJson("/api/v1/news")' in script
    assert 'readJson("/api/v1/anime-news")' in script
    assert "graphql.anilist.co" not in script
    assert "storedPosters" in script
    assert "STORED_POSTER_PATH" in script
    assert "isStoredPosterPath" in script
    assert "location ^~ /posters/" in nginx
    assert "poster-grid" in css
    assert "overflow-wrap: break-word" in css
    assert "text-wrap: pretty" in css
    assert "line-clamp: 4" in css
    assert "Немає постера" in script
    assert "Аніме-новини" in script
    assert "Не вдалося отримати аніме-новини." in script
    assert "Anime News Network" in script
    assert "MelodicVoice news" in script
    assert 'readJson("/api/v1/melodicvoice")' in script
    assert "appendAnimeHeadline" in script
    assert "news-banner" not in script
    assert "news-banner" not in css
    assert "home-news-featured" in script
    assert "home-news-featured" in css
    assert "news-original" in script
    home_news = script.split("function renderHomeNewsItem(", 1)[1].split("function renderHomeNews(", 1)[0]
    assert "allowedAnimeNewsSummary(item)" in home_news
    assert "newsItemBody(item" in home_news
    news_body = script.split("function newsItemBody(", 1)[1].split("function appendAnimeHeadline(", 1)[0]
    assert "animeNewsAttribution(item)" in news_body
    assert "Переказ ШІ" in news_body
    assert "Текст джерела скорочено та перекладено." in news_body
    assert "item.image_url" not in script
    assert 'placeStatusBar(route.name === "today")' in script
    assert "Заголовки акцій" in script
    assert 'readJson("/api/v1/index")' in script
    assert 'readJson("/api/v1/index/history")' in script
    assert "index-chart" in script
    assert "Відкриває графік компанії" not in script
    assert "Оберіть рядок, щоб відкрити графік компанії." in script
    assert 'src="/market-history.js"' in html
    assert 'src="/market-history.js"' in (PUBLIC / "index.html").read_text()
    assert "Демо, це не сигнал купувати." in script
    assert "Прем’єра" in script
    assert "Сайт дати не вигадує" in script
    assert "Назад" not in script
    assert "Далі" not in script
    assert "Пошук" in script
    assert "Знайти тайтл або новину" in script
    assert "Серед збережених тайтлів і новин нічого не знайдено." in script
    assert "renderTitleSearch" in script
    assert "title-search-posters" in script
    assert "title-search-posters" in css
    assert "title-search-state" in css
    assert "function newsThumbnail(" in script
    assert "Немає зображення" not in script
    assert "Усі аніме-новини" in script
    assert 'newsLink("anime", "Усі аніме-новини")' in script
    assert "Популярність" in script
    assert "У тренді" in script
    assert "Смуги" in script
    assert "Список" in script
    assert "Лінія" in script
    assert "Збережено 1 день. Лінію зміни ще не можна намалювати." in script
    assert "AniList popularity" not in script
    assert "AniList trending" not in script
    assert 'readJson("/api/v1/mentions/history"' in script
    assert "decodeHtml" in script
    assert 'headline.lang = "en"' in script
    assert "Мова переказу" in script
    interest = (PUBLIC / "interest-changes.js").read_text()
    assert "Зміни інтересу до аніме" in interest
    assert "Прогноз трендів" not in script
    assert "прогноз" not in interest.lower()
    assert "не сигнал купувати" in script
    assert "rangeCrossesYears" in script
    assert "year: includeYear" in script
    assert "sentiment_score" in script
    assert 'readJson("/api/v1/demo")' in script
    assert 'readJson("/api/v1/feed")' in script
    assert "home-columns" in script
    assert "Популярні тайтли" in script
    assert "renderPopularityTop" in script
    assert "/titles/" in script
    assert "title-calendar" in css
    assert "release-card" in css
    assert "Найближчі релізи" in script
    assert "renderReleaseCard" in script
    assert "Майбутніх дат ще немає. Календар наповниться" in script
    assert "company-board" in script
    assert "ignasi_pattern_s.png" in css
    assert "#222262" in css
    assert "Marck Script" in css
    assert "Scada" in css
    assert "min-height: 44px" in css
    assert "920px" not in css
    assert "minmax(260px, 300px)" in css
    assert "line-clamp: 2" in css
    headline_rule = css.split(".news-reading-list .headline,", 1)[1].split("}", 1)[0]
    assert "line-clamp" not in headline_rule
    assert "overflow: visible" in headline_rule
    assert "max-width: 42rem" in css
    assert ".rank-bar-fill" in css
    assert "location ^~ /demo/" in nginx
    assert "try_files $uri $uri/ /index.html;" in nginx


def test_public_pages_use_the_accepted_title_screens() -> None:
    html = (PUBLIC / "index.html").read_text()
    script = (PUBLIC / "app.js").read_text()
    css = (PUBLIC / "styles.css").read_text()
    nginx = (ROOT / "nginx/nginx.conf").read_text()

    assert 'lang="uk"' in html
    assert 'href="/"' in html
    assert 'href="/prices"' in html
    assert 'href="/ranking"' in html
    assert 'href="/news"' in html
    assert 'href="/calendar"' in html
    assert 'href="/favorites"' in html
    assert "Тайтли" in html
    assert "Аніме Індекс" in html
    assert "Новини" in html
    assert "Календар" in html
    assert "Обране" in html
    assert 'id="tickers"' not in html
    assert "Screen demo" not in html
    assert 'src="/app.js"' in html
    assert 'src="/title-page.js"' in html
    assert 'src="/ranking-page.js"' in html
    assert 'src="/calendar-week.js"' in html
    assert 'src="/favorites.js"' in html
    assert 'href="/styles.css"' in html
    assert 'location.pathname.startsWith("/demo/")' in script
    assert "renderTitleSearch" in script
    assert "renderHomeCalendar" in script
    assert 'readJson("/api/v1/anime-news")' in script
    assert 'readJson("/api/v1/calendar")' in script
    assert "ignasi_pattern_s.png" in css
    assert "#222262" in css
    assert "Marck Script" in css
    assert "Scada" in css
    assert "try_files $uri $uri/ /index.html;" in nginx

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mvs_index.analysis.anime_news import latest_anime_news_payloads
from mvs_index.analysis.collection_days import PartialCollectionReader
from mvs_index.analysis.headlines import latest_news_payloads
from mvs_index.analysis.history import index_history_payload, price_history_payload
from mvs_index.analysis.journal import DISCLAIMER
from mvs_index.analysis.mentions import (
    latest_mention_payloads,
    mention_history_bounds,
    mention_history_payloads,
)
from mvs_index.analysis.news_posters import attach_news_posters
from mvs_index.analysis.payloads import (
    journal_payloads,
    latest_demo_payloads,
    latest_fact_payloads,
    latest_trend_payloads,
)
from mvs_index.analysis.quotes import latest_fx_payload
from mvs_index.analysis.read_payloads import (
    digest_read_payload,
    index_read_payload,
    price_read_payload,
)
from mvs_index.api.anilist_studios import register_anilist_studio_routes
from mvs_index.api.auth import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    LoginRateLimiter,
    PasswordVerifier,
    SessionSigner,
    csrf_matches,
    new_csrf_token,
)
from mvs_index.api.calendar import register_calendar_routes
from mvs_index.api.companies import register_company_routes
from mvs_index.api.episodes import register_episode_routes
from mvs_index.api.favorites import register_favorite_routes
from mvs_index.api.feed import register_feed_routes
from mvs_index.api.melodicvoice import register_melodicvoice_routes
from mvs_index.api.popularity import register_popularity_routes
from mvs_index.api.series import FromDay, ToDay, date_range, register_series_routes
from mvs_index.api.sources import register_source_routes
from mvs_index.api.titles import register_title_routes
from mvs_index.collection.anime_news_sources import ANIME_NEWS_SOURCES, ANN
from mvs_index.collection.posters import fallback_poster
from mvs_index.db.engine import dispose_engine, get_session_factory, init_engine
from mvs_index.db.models import AdminAuditLog, ServiceStatus, Ticker
from mvs_index.settings import Settings, get_settings
from mvs_index.sources.factory import poster_library


class LoginBody(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    signer = SessionSigner(resolved.session_secret)
    verifier = PasswordVerifier(resolved.admin_password_hash)
    limiter = LoginRateLimiter(resolved.login_max_failures, resolved.login_window_seconds)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_engine(resolved)
        yield
        await dispose_engine()

    app = FastAPI(title="MVS-Index", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = resolved
    app.state.signer = signer
    app.state.limiter = limiter
    posters = poster_library(resolved)
    enabled_sources = resolved.enabled_optional_sources

    async def db_session() -> AsyncIterator[AsyncSession]:
        factory = get_session_factory()
        async with factory() as session:
            yield session

    def require_admin_gateway(request: Request) -> None:
        token = request.headers.get("X-MVS-Admin-Gateway", "")
        expected = resolved.admin_gateway_token
        if not token or token != expected:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    def client_key(request: Request) -> str:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        if request.client:
            return request.client.host
        return "unknown"

    def set_csrf_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            CSRF_COOKIE,
            token,
            httponly=False,
            samesite="strict",
            secure=resolved.cookie_secure,
            path="/",
        )

    def set_session_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            SESSION_COOKIE,
            token,
            httponly=True,
            samesite="strict",
            secure=resolved.cookie_secure,
            max_age=SESSION_MAX_AGE,
            path="/",
        )

    def clear_session_cookie(response: Response) -> None:
        response.delete_cookie(SESSION_COOKIE, path="/")

    def require_csrf(request: Request) -> None:
        if not csrf_matches(request.cookies.get(CSRF_COOKIE), request.headers.get("X-CSRF-Token")):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF check failed")

    def require_session(request: Request) -> None:
        token = request.cookies.get(SESSION_COOKIE)
        if not token or signer.read(token) is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")

    @app.get("/healthz")
    async def healthz(session: AsyncSession = Depends(db_session)) -> dict[str, str]:
        await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/v1/status")
    async def public_status(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        rows = (await session.execute(select(ServiceStatus))).scalars().all()
        worker = next((row for row in rows if row.name == "worker"), None)
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "worker_last_seen": worker.last_seen_at.isoformat() if worker else None,
            "stale": worker is None,
        }

    @app.get("/api/v1/tickers")
    async def list_tickers(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        tickers = (await session.execute(select(Ticker).order_by(Ticker.symbol))).scalars().all()
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": [
                {
                    "symbol": ticker.symbol,
                    "name_en": ticker.name_en,
                    "name_uk": ticker.name_uk,
                    "exchange": ticker.exchange,
                    "currency": ticker.currency,
                }
                for ticker in tickers
            ],
        }

    @app.get("/api/v1/prices")
    async def list_prices(
        session: AsyncSession = Depends(db_session),
        symbol: str | None = Query(default=None, min_length=1, max_length=32),
    ) -> dict[str, object]:
        payload = await price_read_payload(
            session,
            datetime.now(UTC).isoformat(),
            symbol=symbol,
        )
        if payload is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        return payload

    @app.get("/api/v1/prices/history")
    async def list_price_history(
        session: AsyncSession = Depends(db_session),
        symbol: str = Query(min_length=1, max_length=32),
    ) -> dict[str, object]:
        payload = await price_history_payload(
            session,
            datetime.now(UTC).isoformat(),
            symbol,
        )
        if payload is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        return payload

    @app.get("/api/v1/index")
    async def read_index(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return await index_read_payload(session, datetime.now(UTC).isoformat())

    @app.get("/api/v1/index/history")
    async def read_index_history(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return await index_history_payload(session, datetime.now(UTC).isoformat())

    @app.get("/api/v1/digest")
    async def read_digest(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return await digest_read_payload(session, datetime.now(UTC).isoformat())

    @app.get("/api/v1/fx")
    async def list_fx(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        requested = datetime.now(UTC).date()
        payload = await latest_fx_payload(session, requested)
        payload["as_of"] = datetime.now(UTC).isoformat()
        return payload

    @app.get("/api/v1/news")
    async def list_news(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": await latest_news_payloads(session),
        }

    @app.api_route("/posters/{filename}", methods=["GET", "HEAD"])
    async def stored_poster(filename: str) -> FileResponse:
        path = posters.existing_file(filename)
        media_type = posters.media_type_for(filename)
        if path is None or media_type is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        cache_control = "public, max-age=86400"
        if fallback_poster(filename) is not None:
            # Revalidate fallback images so disabling a provider takes effect immediately.
            cache_control = "no-store"
        return FileResponse(
            path,
            media_type=media_type,
            headers={"Cache-Control": cache_control},
        )

    @app.get("/api/v1/anime-news")
    async def list_anime_news(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        original_content = resolved.news_summary_ann_original_content.strip()
        items = await latest_anime_news_payloads(session, ann_original_content=original_content)
        await attach_news_posters(session, items, posters)
        editorial = (
            original_content
            if any(item["source"] == ANN.name and item.get("summary") is not None for item in items)
            else None
        )
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": items,
            "editorial_content": editorial,
            "sources": [
                {
                    **source.attribution(),
                    "terms_url": source.terms_url,
                    "summary_permission": source.summary_permission.value,
                    "summary_conditions": source.summary_conditions,
                }
                for source in ANIME_NEWS_SOURCES
            ],
        }

    @app.get("/api/v1/mentions")
    async def list_mentions(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": await latest_mention_payloads(session, posters=posters),
        }

    @app.get("/api/v1/mentions/history")
    async def list_mention_history(
        start: FromDay = None,
        end: ToDay = None,
        session: AsyncSession = Depends(db_session),
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        oldest, newest = await mention_history_bounds(session)
        first, last = date_range(start, end or newest or now.date(), 90, 90)
        return {
            "as_of": now.isoformat(),
            "items": await mention_history_payloads(
                session, posters=posters, start=first, end=last
            ),
            "partial_days": [
                day.isoformat()
                for day in sorted(await PartialCollectionReader(session).read())
                if day >= first and (end is None or day <= last)
            ],
            "from": first.isoformat(),
            "to": last.isoformat(),
            "truncated": oldest is not None and oldest < first,
        }

    @app.get("/api/v1/facts")
    async def list_facts(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": await latest_fact_payloads(session),
        }

    @app.get("/api/v1/trends")
    async def list_trends(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "items": await latest_trend_payloads(session, posters=posters),
        }

    @app.get("/api/v1/demo")
    async def list_demo(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "disclaimer": DISCLAIMER,
            "items": await latest_demo_payloads(session),
        }

    @app.get("/api/v1/journal")
    async def list_journal(session: AsyncSession = Depends(db_session)) -> dict[str, object]:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "disclaimer": DISCLAIMER,
            "items": await journal_payloads(session),
        }

    register_calendar_routes(
        app,
        db_session=db_session,
        require_admin_gateway=require_admin_gateway,
        require_session=require_session,
        require_csrf=require_csrf,
        posters=posters,
        enabled_sources=enabled_sources,
    )
    register_episode_routes(
        app, db_session=db_session, posters=posters, enabled_sources=enabled_sources
    )
    register_source_routes(
        app,
        db_session=db_session,
        require_admin_gateway=require_admin_gateway,
        require_session=require_session,
        enabled_sources=enabled_sources,
    )
    register_company_routes(
        app,
        db_session=db_session,
        require_admin_gateway=require_admin_gateway,
        require_session=require_session,
        require_csrf=require_csrf,
    )
    register_anilist_studio_routes(
        app,
        db_session=db_session,
        require_admin_gateway=require_admin_gateway,
        require_session=require_session,
        require_csrf=require_csrf,
        posters=posters,
    )
    register_favorite_routes(app, db_session=db_session)
    register_feed_routes(
        app, db_session=db_session, posters=posters, enabled_sources=enabled_sources
    )
    register_title_routes(
        app, db_session=db_session, posters=posters, enabled_sources=enabled_sources
    )
    register_popularity_routes(app, db_session=db_session)
    register_series_routes(app, db_session=db_session)
    register_melodicvoice_routes(
        app,
        db_session=db_session,
        require_admin_gateway=require_admin_gateway,
        require_session=require_session,
        require_csrf=require_csrf,
    )

    @app.get("/api/v1/admin/csrf")
    async def admin_csrf(
        request: Request,
        response: Response,
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, str]:
        token = request.cookies.get(CSRF_COOKIE) or new_csrf_token()
        set_csrf_cookie(response, token)
        return {"csrf_token": token}

    @app.post("/api/v1/admin/login")
    async def admin_login(
        body: LoginBody,
        request: Request,
        response: Response,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, str]:
        require_csrf(request)
        key = client_key(request)
        if limiter.too_many(key):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many attempts"
            )
        if not verifier.verify(body.password):
            limiter.record_failure(key)
            session.add(AdminAuditLog(action="login_failed", detail=key))
            await session.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid password")
        limiter.reset(key)
        session.add(AdminAuditLog(action="login", detail="admin"))
        await session.commit()
        set_session_cookie(response, signer.issue())
        return {"status": "ok"}

    @app.post("/api/v1/admin/logout")
    async def admin_logout(
        request: Request,
        response: Response,
        session: AsyncSession = Depends(db_session),
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, str]:
        require_csrf(request)
        require_session(request)
        session.add(AdminAuditLog(action="logout", detail="admin"))
        await session.commit()
        clear_session_cookie(response)
        return {"status": "ok"}

    @app.get("/api/v1/admin/me")
    async def admin_me(
        request: Request,
        _: None = Depends(require_admin_gateway),
    ) -> dict[str, str]:
        require_session(request)
        return {"subject": "admin"}

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    return app

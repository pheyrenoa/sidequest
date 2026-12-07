# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Sidequest ML API (APP_BLUEPRINT.md §9–10.4). Run locally from services/api:
    .venv/bin/uvicorn app.main:app --reload
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sidequest_ml.serving.features import Towers

from .config import ARTIFACTS, Settings, get_settings
from .core import errors
from .core.logging import RequestLogMiddleware, setup_logging
from .core.store import make_store
from .embedder import Embedder
from .judge import QualityJudge
from .ranking import Ranker
from .repo import PgRepo
from .routes import admin, events, feed, misc, publish


def create_app(s: Settings | None = None, repo=None, store=None, embedder=None, judge=None) -> FastAPI:
    s = s or get_settings()
    setup_logging()
    if s.sentry_dsn:
        import sentry_sdk
        sentry_sdk.init(dsn=s.sentry_dsn, environment=s.env, traces_sample_rate=0.1, send_default_pii=False)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.repo is None:
            if not s.database_url:
                raise RuntimeError("DATABASE_URL is not set")
            app.state.repo = PgRepo(s.database_url)
        app.state.ranker = Ranker(app.state.repo, app.state.store, app.state.towers, s)
        yield
        pool = getattr(app.state.repo, "pool", None)
        if pool is not None:
            pool.close()

    app = FastAPI(title="Sidequest API", version="0.1.0", lifespan=lifespan)
    app.state.repo = repo
    app.state.store = store or make_store(s)
    app.state.towers = Towers(ARTIFACTS / "towers.npz")
    app.state.embedder = embedder or Embedder(s.fastembed_cache_dir)
    app.state.judge = judge or QualityJudge(s.anthropic_api_key)
    errors.install(app)
    app.add_middleware(RequestLogMiddleware, model_version=s.model_version)
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
                       allow_methods=["GET", "POST"], allow_headers=["authorization", "content-type", "x-request-id"])
    for r in (feed.router, events.router, publish.router, admin.router, misc.router):
        app.include_router(r)
    return app


app = create_app()

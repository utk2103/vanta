from __future__ import annotations

import asyncio

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import ensure_api_token, get_config
from app.db import session
from app.db.migrate import init_db
from app.db.models import LOCAL_USER
from app.exceptions import HTTPError
from app.lifespan import LifespanManager, lifespan
from app.logger import logger
from app.routes import batch, capture, fs, health, jobs, media, ops, presets
from app.services.jobs import recover_on_startup
from app.services.presets import seed_defaults
from app.services.worker import JobWorker

API_PREFIX = "/api/v1"

# (router, prefix): "" for meta routes like /health, API_PREFIX for feature routes.
ROUTERS: list[tuple[APIRouter, str]] = [
    (health.router, ""),
    (media.router, API_PREFIX),
    (ops.router, API_PREFIX),
    (capture.router, API_PREFIX),
    (presets.router, API_PREFIX),
    (batch.router, API_PREFIX),
    (jobs.router, API_PREFIX),
    (fs.router, API_PREFIX),
]


def create_app() -> FastAPI:
    cfg = get_config()
    app = FastAPI(title=cfg.app_name, version=cfg.app_version, lifespan=lifespan)
    worker = JobWorker(cfg.max_concurrent_jobs)
    manager = LifespanManager()

    @manager.on_startup
    async def _startup() -> None:
        ensure_api_token()
        await asyncio.to_thread(init_db)
        with session.SessionLocal() as db:
            recovered = recover_on_startup(db)
            seed_defaults(db, LOCAL_USER)
        if recovered:
            logger.warning("Marked %d interrupted job(s) as failed", recovered)
        await worker.start()

    manager.on_shutdown(worker.stop)
    app.state.worker = worker
    app.state.lifespan_manager = manager

    origins = list(cfg.allow_origins)
    if cfg.extension_id:
        origins.append(f"chrome-extension://{cfg.extension_id}")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Range"],
    )

    @app.exception_handler(HTTPError)
    async def _handle_domain_error(_: Request, exc: HTTPError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.__class__.__name__, "detail": exc.detail},
        )

    for router, prefix in ROUTERS:
        app.include_router(router, prefix=prefix)

    return app


app = create_app()

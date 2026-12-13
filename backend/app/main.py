from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import analysis, dashboard, demo, findings, remediations, uploads
from app.config import settings
from app.database import init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="CosOpt — Cloud Cost Optimizer & Remediation Engine",
        version=__version__,
        description=(
            "Deterministic, explainable cloud cost analysis. Upload AWS billing, inventory and utilization "
            "data, detect waste with configurable rules, estimate savings, and review generated remediation. "
            "**Remediation execution is simulated only. CosOpt never connects to AWS.**"
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def prevent_api_caching(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response
    for module in (uploads, analysis, findings, remediations, dashboard, demo):
        app.include_router(module.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok", "version": __version__, "execution_mode": "simulation_only", "llm_used": False}

    return app


app = create_app()

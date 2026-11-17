"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

from stone_estimator import __version__
from stone_estimator.api.estimate import router as estimate_router
from stone_estimator.config import get_settings
from stone_estimator.db.deps import get_db
from stone_estimator.db.session import dispose_engine


class HealthResponse(BaseModel):
    status: str
    version: str


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    yield
    dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=__version__, lifespan=_lifespan)
    # Database routes depend on get_db. It binds app.tenant_id for that request.
    # /health and /v1/estimate/check do not open a session.
    app.state.get_db = get_db

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__)

    app.include_router(estimate_router)
    # TODO: intake, quotes (save/approve) and PDF routes.
    return app


app = create_app()

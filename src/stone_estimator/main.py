"""FastAPI application entry point."""

from fastapi import FastAPI
from pydantic import BaseModel

from stone_estimator import __version__
from stone_estimator.config import get_settings


class HealthResponse(BaseModel):
    status: str
    version: str


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=__version__)

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__)

    # TODO: mount the quote pipeline routes (intake, price, review, render) here.
    return app


app = create_app()

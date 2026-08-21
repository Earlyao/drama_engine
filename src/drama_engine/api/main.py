"""FastAPI application entry point."""

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

from drama_engine.config.settings import get_settings


class HealthResponse(BaseModel):
    """Health endpoint response."""

    status: str

    model_config = ConfigDict(extra="forbid")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    settings = get_settings()
    return FastAPI(title=settings.app_name, debug=settings.debug)


app = create_app()


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return API liveness status."""

    return HealthResponse(status="ok")

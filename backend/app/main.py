"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.routes import events_router, health_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    description="SantaBridge local development API foundation.",
)
app.include_router(health_router)
app.include_router(events_router, prefix="/api/v1")

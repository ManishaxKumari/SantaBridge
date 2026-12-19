"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.routes import assignments_router, auth_router, draws_router, events_router, health_router, participants_router, settings_router, wishlists_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    description="SantaBridge local development API foundation.",
)
app.include_router(health_router)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(events_router, prefix="/api/v1")
app.include_router(participants_router, prefix="/api/v1")
app.include_router(wishlists_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(draws_router, prefix="/api/v1")
app.include_router(assignments_router, prefix="/api/v1")

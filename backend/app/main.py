"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import assignments_router, auth_router, draws_router, events_router, health_router, invitations_router, participants_router, private_router, settings_router, wishlists_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    description="SantaBridge local development API foundation.",
)
if settings.cors_allowed_origins:
    # Exact origins only (no wildcard): the API takes Bearer tokens, not cookies.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allowed_origins),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Cognito-ID-Token"],
        max_age=600,
    )
app.include_router(health_router)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(private_router, prefix="/api/v1")
app.include_router(events_router, prefix="/api/v1")
app.include_router(invitations_router, prefix="/api/v1")
app.include_router(participants_router, prefix="/api/v1")
app.include_router(wishlists_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(draws_router, prefix="/api/v1")
app.include_router(assignments_router, prefix="/api/v1")

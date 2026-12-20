"""HTTP route modules."""

from .health import router as health_router
from .events import router as events_router
from .participants import router as participants_router
from .wishlists import router as wishlists_router
from .settings import router as settings_router
from .draws import assignments_router, router as draws_router
from .auth import router as auth_router
from .invitations import router as invitations_router
from .private import router as private_router

__all__ = ["assignments_router", "auth_router", "draws_router", "events_router", "health_router", "invitations_router", "participants_router", "private_router", "settings_router", "wishlists_router"]

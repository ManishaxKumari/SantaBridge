"""HTTP route modules."""

from .health import router as health_router
from .events import router as events_router
from .participants import router as participants_router
from .wishlists import router as wishlists_router

__all__ = ["events_router", "health_router", "participants_router", "wishlists_router"]

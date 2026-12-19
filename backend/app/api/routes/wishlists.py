"""Private wishlist submission and self-retrieval endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_wishlist_service
from app.repositories.wishlist_repository import WishlistRepositoryConflictError
from app.schemas.wishlists import WishlistResponse, WishlistSubmitRequest
from app.services.event_service import EventNotFoundError
from app.services.wishlist_service import (
    WishlistAccessError,
    WishlistDeadlinePassedError,
    WishlistEventClosedError,
    WishlistService,
)

router = APIRouter(prefix="/events/{event_id}/wishlist", tags=["wishlists"])


@router.post("", response_model=WishlistResponse, status_code=200)
def submit_wishlist(
    event_id: str,
    request: WishlistSubmitRequest,
    service: WishlistService = Depends(get_wishlist_service),
) -> WishlistResponse:
    try:
        return service.submit(event_id, request)
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    except WishlistAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except WishlistEventClosedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except WishlistDeadlinePassedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except WishlistRepositoryConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/me", response_model=WishlistResponse)
def get_my_wishlist(
    event_id: str,
    user_id: str = Query(min_length=1, max_length=128),
    service: WishlistService = Depends(get_wishlist_service),
) -> WishlistResponse:
    try:
        return service.get_mine(event_id, user_id)
    except EventNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Event not found.") from exc
    except WishlistAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

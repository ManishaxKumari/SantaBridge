"""Organizer endpoint for generating a private draw."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_current_user_id, get_draw_service, get_event_repository, get_wishlist_repository
from app.matching import MatchingError
from app.schemas.draws import (
    AssignmentResponse,
    DrawCreateRequest,
    DrawResponse,
    RevealRequest,
    RevealResponse,
)
from app.services.draw_service import (
    DrawAccessError,
    DrawConflictError,
    DrawPersistenceError,
    DrawService,
    InsufficientParticipantsError,
    AssignmentAccessError,
)
from app.repositories.wishlist_repository import WishlistRepository
from app.repositories.event_repository import EventRepository
from app.schemas.wishlists import GiftDiscoveryResponse, RecipientWishlistResponse
from app.services.event_service import EventNotFoundError
from app.services.wishlist_service import GENERAL_SEARCH_QUERY, amazon_search_url
from app.services.event_service import EventService

router = APIRouter(prefix="/events/{event_id}/draws", tags=["draws"])
assignments_router = APIRouter(
    prefix="/events/{event_id}/assignments", tags=["assignments"]
)


@router.post("", response_model=DrawResponse, status_code=status.HTTP_201_CREATED)
def create_draw(
    event_id: str,
    request: DrawCreateRequest,
    service: DrawService = Depends(get_draw_service),
    user_id: str = Depends(get_current_user_id),
) -> DrawResponse:
    try:
        return service.generate_draw(event_id, user_id, request.expected_draw_version)
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "event_not_found", "message": "Event not found."},
        ) from exc
    except DrawAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "organizer_required", "message": str(exc)},
        ) from exc
    except (DrawConflictError, InsufficientParticipantsError) as exc:
        code = (
            "insufficient_participants"
            if isinstance(exc, InsufficientParticipantsError)
            else "draw_conflict"
        )
        raise HTTPException(
            status_code=409,
            detail={"code": code, "message": str(exc)},
        ) from exc
    except MatchingError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "matching_failed", "message": str(exc)},
        ) from exc
    except DrawPersistenceError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "draw_persistence_failed", "message": str(exc)},
        ) from exc


@router.post(
    "/{draw_version}/reveal",
    response_model=RevealResponse,
    status_code=status.HTTP_200_OK,
)
def reveal_draw(
    event_id: str,
    draw_version: int,
    request: RevealRequest,
    service: DrawService = Depends(get_draw_service),
    user_id: str = Depends(get_current_user_id),
) -> RevealResponse:
    try:
        return service.reveal_draw(
            event_id,
            user_id,
            draw_version,
            request.expected_draw_version,
        )
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "event_not_found", "message": "Event not found."},
        ) from exc
    except DrawAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "organizer_required", "message": str(exc)},
        ) from exc
    except DrawConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "draw_not_revealable", "message": str(exc)},
        ) from exc


@assignments_router.get("/me", response_model=AssignmentResponse)
def get_my_assignment(
    event_id: str,
    service: DrawService = Depends(get_draw_service),
    user_id: str = Depends(get_current_user_id),
) -> AssignmentResponse:
    try:
        return service.get_my_assignment(event_id, user_id)
    except EventNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "event_not_found", "message": "Event not found."},
        ) from exc
    except AssignmentAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "participant_required", "message": str(exc)},
        ) from exc
    except DrawConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "assignment_unavailable", "message": str(exc)},
        ) from exc


@assignments_router.get("/me/wishlist", response_model=RecipientWishlistResponse)
def get_my_recipient_wishlist(
    event_id: str,
    service: DrawService = Depends(get_draw_service),
    events: EventRepository = Depends(get_event_repository),
    wishlists: WishlistRepository = Depends(get_wishlist_repository),
    user_id: str = Depends(get_current_user_id),
) -> RecipientWishlistResponse:
    """The caller's own recipient's wishlist. Same gate as /assignments/me:
    revealed event, active caller, valid current assignment."""
    assignment = get_my_assignment(event_id, service, user_id)
    event = EventService(events).get_event(event_id)
    recipient = assignment.recipient
    saved = wishlists.get_for_participant(event_id, recipient.participant_id)
    discovery = (
        GiftDiscoveryResponse(
            amazon_search_url=amazon_search_url(GENERAL_SEARCH_QUERY, event.budget.amount),
            search_query=GENERAL_SEARCH_QUERY,
            max_price=event.budget.amount,
        )
        if saved is not None
        else GiftDiscoveryResponse(
            amazon_search_url=amazon_search_url(GENERAL_SEARCH_QUERY, event.budget.amount),
            search_query=GENERAL_SEARCH_QUERY,
            max_price=event.budget.amount,
        )
    )
    items = [
        item.model_copy(update={
            "amazon_search_url": amazon_search_url(
                item.product_name,
                min(event.budget.amount, item.max_preferred_price)
                if item.max_preferred_price is not None
                else event.budget.amount,
            )
        })
        for item in saved.items
    ] if saved else []
    return RecipientWishlistResponse(
        event_id=event_id,
        draw_version=assignment.draw_version,
        recipient_participant_id=recipient.participant_id,
        recipient_display_name=recipient.display_name,
        submitted=bool(saved and saved.submitted),
        items=items,
        updated_at=saved.updated_at if saved else None,
        discovery=discovery,
    )

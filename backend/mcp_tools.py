from typing import Any, Optional
from sqlalchemy.orm import Session

from backend import commerce_service
from backend.guardrails import GuardrailViolation
from backend.models import User


def _error_payload(exc: GuardrailViolation) -> dict[str, Any]:
    return {
        "ok": False,
        "error": exc.code,
        "message": exc.message,
    }


def tool_search_restaurants(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    veg_only: Optional[bool] = None,
    jain_friendly: Optional[bool] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    exclude_allergens: Optional[list[str]] = None,
    max_eta: Optional[int] = None,
    query: Optional[str] = None,
    open_only: bool = True,
    limit: int = 15,
) -> dict[str, Any]:
    try:
        restaurants = commerce_service.search_restaurants(
            db=db,
            user=user,
            city=city,
            cuisine=cuisine,
            veg_only=veg_only,
            jain_friendly=jain_friendly,
            max_price=max_price,
            min_rating=min_rating,
            min_spice=min_spice,
            max_spice=max_spice,
            exclude_allergens=exclude_allergens,
            max_eta=max_eta,
            q=query,
            open_only=open_only,
            limit=limit,
        )
        return {
            "ok": True,
            "count": len(restaurants),
            "user_profile_applied": {
                "diet": user.diet,
                "allergens": user.allergens or [],
                "city": city or user.city,
            },
            "restaurants": restaurants,
        }
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    only_safe: bool = False,
) -> dict[str, Any]:
    try:
        menu = commerce_service.get_menu(
            db=db,
            restaurant_id=restaurant_id,
            user=user,
            max_price=max_price,
            max_eta=max_eta,
            min_spice=min_spice,
            max_spice=max_spice,
            only_safe=only_safe,
        )
        return {"ok": True, **menu}
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> dict[str, Any]:
    try:
        cart = commerce_service.add_to_cart(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
            replace_cart=replace_cart,
        )
        return {"ok": True, "cart": cart}
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_view_cart(db: Session, user: User) -> dict[str, Any]:
    try:
        cart = commerce_service.view_cart(db=db, user=user)
        return {"ok": True, "cart": cart}
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_preview_order(
    db: Session,
    user: User,
    high_value_approved: bool = False,
    budget_override_approved: bool = False,
) -> dict[str, Any]:
    try:
        preview = commerce_service.preview_order(
            db=db,
            user=user,
            high_value_approved=high_value_approved,
            budget_override_approved=budget_override_approved,
        )
        return {"ok": True, **preview}
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_approved: bool = False,
    budget_override_approved: bool = False,
) -> dict[str, Any]:
    try:
        order = commerce_service.place_order(
            db=db,
            user=user,
            confirmation_id=confirmation_id,
            high_value_approved=high_value_approved,
            budget_override_approved=budget_override_approved,
        )
        return {"ok": True, "order": order}
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_track_order(
    db: Session,
    user: User,
    order_id: str,
) -> dict[str, Any]:
    try:
        order = commerce_service.track_order(db=db, user=user, order_id=order_id)
        return {"ok": True, "order": order}
    except GuardrailViolation as exc:
        return _error_payload(exc)


def tool_cancel_order(
    db: Session,
    user: User,
    order_id: str,
) -> dict[str, Any]:
    try:
        order = commerce_service.cancel_order(db=db, user=user, order_id=order_id)
        return {"ok": True, "order": order}
    except GuardrailViolation as exc:
        return _error_payload(exc)

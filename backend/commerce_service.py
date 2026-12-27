from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.config import settings
from backend.eta import compute_delivery_fee, compute_dish_eta, compute_travel_minutes, resolve_user_coords
from backend.guardrails import (
    GuardrailViolation,
    is_dish_allergen_safe,
    is_dish_diet_safe,
    normalize_allergens,
    normalize_diet,
    sanitize_untrusted_text,
    validate_budget_and_threshold,
    validate_dish_for_user,
)
from backend.models import CartItem, Dish, Order, OrderConfirmation, Restaurant, User

CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}
ORDER_FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _canonical_cart_hash(restaurant_id: str, items: list[dict[str, Any]], total: int) -> str:
    canonical = {
        "restaurant_id": restaurant_id,
        "total": total,
        "items": sorted(
            [
                {
                    "dish_id": item["dish_id"],
                    "quantity": item["quantity"],
                    "unit_price": item["unit_price"],
                }
                for item in items
            ],
            key=lambda x: x["dish_id"],
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _serialize_restaurant(
    r: Restaurant,
    user: Optional[User] = None,
    user_city: Optional[str] = None,
) -> dict[str, Any]:
    u_city = (user.city if user else None) or user_city or r.city
    u_lat = user.lat if user else None
    u_lng = user.lng if user else None
    travel = compute_travel_minutes(r.lat, r.lng, r.city, u_city, u_lat, u_lng)
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "description": sanitize_untrusted_text(r.description),
        "lat": r.lat,
        "lng": r.lng,
        "rating": r.rating,
        "open_hours": r.open_hours,
        "is_open": bool(r.is_open),
        "price_band": r.price_band,
        "travel_minutes": travel,
    }


def _serialize_dish(
    d: Dish,
    r: Restaurant,
    user: Optional[User] = None,
    user_city: Optional[str] = None,
) -> dict[str, Any]:
    u_city = (user.city if user else None) or user_city or r.city
    u_lat = user.lat if user else None
    u_lng = user.lng if user else None
    eta = compute_dish_eta(d.prep_minutes, r.lat, r.lng, r.city, u_city, u_lat, u_lng)

    diet_safe = True
    allergen_safe = True
    reasons: list[str] = []
    if user is not None:
        ok_d, msg_d = is_dish_diet_safe(d, user.diet)
        ok_a, msg_a = is_dish_allergen_safe(d, user.allergens or [])
        diet_safe = ok_d
        allergen_safe = ok_a
        if msg_d:
            reasons.append(msg_d)
        if msg_a:
            reasons.append(msg_a)

    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "restaurant_name": r.name,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": bool(d.jain_friendly),
        "spice_level": d.spice_level,
        "allergens": list(d.allergens or []),
        "allergens_known": bool(d.allergens_known),
        "price": d.price,
        "prep_minutes": d.prep_minutes,
        "eta_minutes": eta,
        "rating": d.rating,
        "diet_safe": diet_safe,
        "allergen_safe": allergen_safe,
        "is_safe_for_user": diet_safe and allergen_safe,
        "safety_reason": "; ".join(reasons) if reasons else None,
    }


def _serialize_order(o: Order, restaurant_name: str) -> dict[str, Any]:
    return {
        "id": o.id,
        "user_id": o.user_id,
        "restaurant_id": o.restaurant_id,
        "restaurant_name": restaurant_name,
        "confirmation_id": o.confirmation_id,
        "status": o.status,
        "items": o.items_json,
        "subtotal": o.subtotal,
        "delivery_fee": o.delivery_fee,
        "total": o.total,
        "eta_minutes": o.eta_minutes,
        "delivery_city": o.delivery_city,
        "cancellable": o.status in CANCELLABLE_STATUSES,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "status_updated_at": o.status_updated_at.isoformat() if o.status_updated_at else None,
    }


def search_restaurants(
    db: Session,
    user: Optional[User] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    veg_only: Optional[bool] = None,
    jain_friendly: Optional[bool] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    exclude_allergens: Optional[list[str]] = None,
    max_eta: Optional[int] = None,
    q: Optional[str] = None,
    open_only: bool = False,
    limit: int = 30,
) -> list[dict[str, Any]]:
    query = db.query(Restaurant)

    effective_city = city if city is not None else (user.city if user else None)
    if effective_city:
        query = query.filter(Restaurant.city.ilike(effective_city.strip()))
    if cuisine:
        query = query.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        query = query.filter(Restaurant.rating >= float(min_rating))
    if open_only:
        query = query.filter(Restaurant.is_open.is_(True))

    restaurants = query.all()

    effective_diet = user.diet if user else (normalize_diet(diet) if diet else None)
    requested_diet = normalize_diet(diet) if diet else None

    combined_allergens = normalize_allergens(
        list(user.allergens or []) if user else []
    )
    if exclude_allergens:
        for a in normalize_allergens(exclude_allergens):
            if a not in combined_allergens:
                combined_allergens.append(a)

    q_lower = q.strip().lower() if q else ""

    results: list[dict[str, Any]] = []
    for r in restaurants:
        travel = compute_travel_minutes(
            r.lat,
            r.lng,
            r.city,
            effective_city or r.city,
            user.lat if user else None,
            user.lng if user else None,
        )
        dishes = db.query(Dish).filter(Dish.restaurant_id == r.id).all()

        matching_dishes: list[dict[str, Any]] = []
        for d in dishes:
            if effective_diet:
                ok_d, _ = is_dish_diet_safe(d, effective_diet)
                if not ok_d:
                    continue
            if requested_diet and not is_dish_diet_safe(d, requested_diet)[0]:
                continue
            if veg_only and d.veg_type != "veg":
                continue
            if jain_friendly is True and not (d.veg_type == "veg" and d.jain_friendly):
                continue
            if combined_allergens:
                ok_a, _ = is_dish_allergen_safe(d, combined_allergens)
                if not ok_a:
                    continue
            if max_price is not None and d.price > int(max_price):
                continue
            if min_spice is not None and d.spice_level < int(min_spice):
                continue
            if max_spice is not None and d.spice_level > int(max_spice):
                continue
            eta = d.prep_minutes + travel
            if max_eta is not None and eta > int(max_eta):
                continue
            if q_lower:
                in_rest = (
                    q_lower in r.name.lower()
                    or q_lower in r.cuisine.lower()
                )
                in_dish = q_lower in d.name.lower()
                if not (in_rest or in_dish):
                    continue
            matching_dishes.append(_serialize_dish(d, r, user, effective_city))

        has_dish_filters = any(
            x is not None
            for x in (
                diet,
                veg_only,
                jain_friendly,
                max_price,
                min_spice,
                max_spice,
                max_eta,
            )
        ) or bool(exclude_allergens) or bool(q_lower)

        if (has_dish_filters or effective_diet or combined_allergens) and not matching_dishes:
            continue

        if not matching_dishes and not has_dish_filters:
            matching_dishes = [_serialize_dish(d, r, user, effective_city) for d in dishes]

        matching_dishes.sort(key=lambda x: (-x["rating"], x["price"], x["eta_minutes"]))
        base = _serialize_restaurant(r, user, effective_city)
        base["matching_dishes_count"] = len(matching_dishes)
        base["min_dish_price"] = min((d["price"] for d in matching_dishes), default=None)
        base["min_eta_minutes"] = min((d["eta_minutes"] for d in matching_dishes), default=None)
        base["sample_dishes"] = matching_dishes[:3]
        results.append(base)

    results.sort(
        key=lambda item: (
            0 if item["is_open"] else 1,
            -(item["rating"] or 0),
            item["min_eta_minutes"] or 999,
        )
    )
    return results[: max(1, min(limit, 120))]


def get_restaurant(db: Session, restaurant_id: str, user: Optional[User] = None) -> dict[str, Any]:
    r = db.get(Restaurant, restaurant_id.strip())
    if not r:
        raise GuardrailViolation("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found.", 404)
    return _serialize_restaurant(r, user)


def get_menu(
    db: Session,
    restaurant_id: str,
    user: Optional[User] = None,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    only_safe: bool = False,
) -> dict[str, Any]:
    r = db.get(Restaurant, restaurant_id.strip())
    if not r:
        raise GuardrailViolation("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found.", 404)

    dishes = db.query(Dish).filter(Dish.restaurant_id == r.id).order_by(Dish.id).all()
    serialized: list[dict[str, Any]] = []
    for d in dishes:
        item = _serialize_dish(d, r, user)
        if only_safe and not item["is_safe_for_user"]:
            continue
        if max_price is not None and item["price"] > int(max_price):
            continue
        if max_eta is not None and item["eta_minutes"] > int(max_eta):
            continue
        if min_spice is not None and item["spice_level"] < int(min_spice):
            continue
        if max_spice is not None and item["spice_level"] > int(max_spice):
            continue
        serialized.append(item)

    return {
        "restaurant": _serialize_restaurant(r, user),
        "total_dishes": len(dishes),
        "returned_dishes": len(serialized),
        "dishes": serialized,
    }


def search_dishes(
    db: Session,
    user: Optional[User] = None,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    restaurant_id: Optional[str] = None,
    veg_type: Optional[str] = None,
    jain_friendly: Optional[bool] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    exclude_allergens: Optional[list[str]] = None,
    max_eta: Optional[int] = None,
    q: Optional[str] = None,
    open_only: bool = True,
    limit: int = 40,
) -> list[dict[str, Any]]:
    query = db.query(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)

    effective_city = city if city is not None else (user.city if user else None)
    if effective_city:
        query = query.filter(Restaurant.city.ilike(effective_city.strip()))
    if cuisine:
        query = query.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if restaurant_id:
        query = query.filter(Restaurant.id == restaurant_id.strip())
    if open_only:
        query = query.filter(Restaurant.is_open.is_(True))
    if veg_type:
        query = query.filter(Dish.veg_type == veg_type.strip().lower())
    if jain_friendly is True:
        query = query.filter(Dish.jain_friendly.is_(True), Dish.veg_type == "veg")
    if max_price is not None:
        query = query.filter(Dish.price <= int(max_price))
    if min_rating is not None:
        query = query.filter(Dish.rating >= float(min_rating))
    if min_spice is not None:
        query = query.filter(Dish.spice_level >= int(min_spice))
    if max_spice is not None:
        query = query.filter(Dish.spice_level <= int(max_spice))
    if q:
        q_like = f"%{q.strip()}%"
        query = query.filter(Dish.name.ilike(q_like) | Restaurant.name.ilike(q_like))

    rows = query.all()
    extra_allergens = normalize_allergens(exclude_allergens or [])

    results: list[dict[str, Any]] = []
    for d, r in rows:
        if user is not None:
            ok_d, _ = is_dish_diet_safe(d, user.diet)
            if not ok_d:
                continue
            ok_a, _ = is_dish_allergen_safe(d, list(user.allergens or []) + extra_allergens)
            if not ok_a:
                continue
        elif extra_allergens:
            ok_a, _ = is_dish_allergen_safe(d, extra_allergens)
            if not ok_a:
                continue

        item = _serialize_dish(d, r, user, effective_city)
        if max_eta is not None and item["eta_minutes"] > int(max_eta):
            continue
        results.append(item)

    results.sort(key=lambda x: (-x["rating"], x["eta_minutes"], x["price"]))
    return results[: max(1, min(limit, 100))]


def view_cart(db: Session, user: User) -> dict[str, Any]:
    rows = (
        db.query(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, CartItem.restaurant_id == Restaurant.id)
        .filter(CartItem.user_id == user.id)
        .order_by(CartItem.id)
        .all()
    )
    if not rows:
        return {
            "user_id": user.id,
            "restaurant": None,
            "items": [],
            "item_count": 0,
            "subtotal": 0,
            "delivery_fee": 0,
            "total": 0,
            "eta_minutes": 0,
            "currency": "INR",
        }

    restaurant = rows[0][2]
    travel = compute_travel_minutes(
        restaurant.lat, restaurant.lng, restaurant.city, user.city, user.lat, user.lng
    )
    items: list[dict[str, Any]] = []
    subtotal = 0
    max_prep = 0
    total_qty = 0
    for ci, dish, rest in rows:
        line_total = dish.price * ci.quantity
        subtotal += line_total
        total_qty += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        items.append(
            {
                "id": ci.id,
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": ci.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "jain_friendly": bool(dish.jain_friendly),
                "spice_level": dish.spice_level,
                "allergens": list(dish.allergens or []),
                "prep_minutes": dish.prep_minutes,
                "eta_minutes": dish.prep_minutes + travel,
            }
        )

    delivery_fee = compute_delivery_fee(subtotal)
    total = subtotal + delivery_fee
    return {
        "user_id": user.id,
        "restaurant": _serialize_restaurant(restaurant, user),
        "items": items,
        "item_count": total_qty,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "eta_minutes": max_prep + travel,
        "currency": "INR",
    }


def _validate_prospective_budget(user: User, subtotal: int, budget_override_approved: bool = False) -> None:
    total = subtotal + compute_delivery_fee(subtotal)
    if user.budget and total > user.budget and not budget_override_approved:
        raise GuardrailViolation(
            "BUDGET_EXCEEDED",
            f"Proposed total ₹{total} exceeds your budget of ₹{user.budget}.",
        )


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    budget_override_approved: bool = False,
) -> dict[str, Any]:
    if quantity < 1 or quantity > 50:
        raise GuardrailViolation("INVALID_QUANTITY", "Quantity must be between 1 and 50.", 400)

    dish = db.get(Dish, dish_id.strip())
    if not dish:
        raise GuardrailViolation("DISH_NOT_FOUND", f"Dish '{dish_id}' not found.", 404)

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant:
        raise GuardrailViolation("RESTAURANT_NOT_FOUND", "Restaurant not found.", 404)

    if not restaurant.is_open:
        raise GuardrailViolation(
            "RESTAURANT_CLOSED",
            f"Restaurant '{restaurant.name}' is currently closed and cannot accept orders.",
            400,
        )

    # Mandatory code-level diet & allergen guardrails
    validate_dish_for_user(dish, user)

    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    subtotal = sum(
        db.get(Dish, ci.dish_id).price * ci.quantity
        for ci in existing_items
        if not replace_cart
    )
    _validate_prospective_budget(user, subtotal + dish.price * quantity, budget_override_approved)
    if existing_items and replace_cart:
        for ci in existing_items:
            db.delete(ci)
        db.flush()
        existing_items = []
    if existing_items:
        other_rest_ids = {ci.restaurant_id for ci in existing_items if ci.restaurant_id != restaurant.id}
        if other_rest_ids:
            if not replace_cart:
                other_rest = db.get(Restaurant, next(iter(other_rest_ids)))
                other_name = other_rest.name if other_rest else next(iter(other_rest_ids))
                raise GuardrailViolation(
                    "CART_RESTAURANT_CONFLICT",
                    (
                        f"Your cart currently has items from '{other_name}'. "
                        "Please clear your cart or pass replace_cart=true to order from another restaurant."
                    ),
                    409,
                )
            for ci in existing_items:
                db.delete(ci)
            db.flush()

    same_item = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
        .first()
    )
    if same_item:
        new_qty = same_item.quantity + quantity
        if new_qty > 50:
            raise GuardrailViolation("INVALID_QUANTITY", "Total quantity for a dish cannot exceed 50.", 400)
        same_item.quantity = new_qty
    else:
        db.add(
            CartItem(
                user_id=user.id,
                restaurant_id=restaurant.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )

    db.commit()
    return view_cart(db, user)


def update_cart_item(db: Session, user: User, item_id: int | str, quantity: int,
                     budget_override_approved: bool = False) -> dict[str, Any]:
    if quantity < 0 or quantity > 50:
        raise GuardrailViolation("INVALID_QUANTITY", "Quantity must be between 0 and 50.", 400)

    ci = None
    if isinstance(item_id, int) or str(item_id).isdigit():
        ci = (
            db.query(CartItem)
            .filter(CartItem.id == int(item_id), CartItem.user_id == user.id)
            .first()
        )
    if ci is None:
        ci = (
            db.query(CartItem)
            .filter(CartItem.dish_id == str(item_id).strip(), CartItem.user_id == user.id)
            .first()
        )
    if not ci:
        raise GuardrailViolation("CART_ITEM_NOT_FOUND", "Cart item not found.", 404)

    if quantity == 0:
        db.delete(ci)
    else:
        dish = db.get(Dish, ci.dish_id)
        if not dish:
            raise GuardrailViolation("DISH_NOT_FOUND", "Dish no longer exists.", 404)
        validate_dish_for_user(dish, user)
        rows = db.query(CartItem).filter(CartItem.user_id == user.id).all()
        subtotal = sum(db.get(Dish, row.dish_id).price * row.quantity for row in rows if row.id != ci.id)
        _validate_prospective_budget(user, subtotal + dish.price * quantity, budget_override_approved)
        ci.quantity = quantity

    db.commit()
    return view_cart(db, user)


def replace_cart_item(db: Session, user: User, item_id: int, dish_id: str, quantity: int) -> dict[str, Any]:
    item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.user_id == user.id).first()
    dish = db.get(Dish, dish_id)
    if not item or not dish or dish.restaurant_id != item.restaurant_id:
        raise GuardrailViolation("INVALID_REPLACEMENT", "The item or replacement is no longer available.")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant or not restaurant.is_open or quantity < 1 or quantity > 50:
        raise GuardrailViolation("INVALID_REPLACEMENT", "The replacement is unavailable.")
    validate_dish_for_user(dish, user)
    rows = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if any(row.id != item.id and row.dish_id == dish.id for row in rows):
        raise GuardrailViolation("DUPLICATE_ITEM", "That dish is already in the cart.")
    subtotal = sum(db.get(Dish, row.dish_id).price * row.quantity for row in rows if row.id != item.id)
    _validate_prospective_budget(user, subtotal + dish.price * quantity)
    item.dish_id = dish.id
    item.quantity = quantity
    db.commit()
    return view_cart(db, user)


def remove_cart_item(db: Session, user: User, item_id: int | str) -> dict[str, Any]:
    ci = None
    if isinstance(item_id, int) or str(item_id).isdigit():
        ci = (
            db.query(CartItem)
            .filter(CartItem.id == int(item_id), CartItem.user_id == user.id)
            .first()
        )
    if ci is None:
        ci = (
            db.query(CartItem)
            .filter(CartItem.dish_id == str(item_id).strip(), CartItem.user_id == user.id)
            .first()
        )
    if not ci:
        raise GuardrailViolation("CART_ITEM_NOT_FOUND", "Cart item not found.", 404)
    db.delete(ci)
    db.commit()
    return view_cart(db, user)


def clear_cart(db: Session, user: User) -> dict[str, Any]:
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    return view_cart(db, user)


def _validate_cart_rows_for_checkout(
    db: Session,
    user: User,
    high_value_approved: bool,
    budget_override_approved: bool,
) -> tuple[Restaurant, dict[str, Any]]:
    cart = view_cart(db, user)
    if not cart["items"]:
        raise GuardrailViolation("EMPTY_CART", "Your cart is empty. Add items before previewing or ordering.", 400)

    restaurant = db.get(Restaurant, cart["restaurant"]["id"])
    if not restaurant or not restaurant.is_open:
        raise GuardrailViolation(
            "RESTAURANT_CLOSED",
            "The selected restaurant is closed and cannot accept orders.",
            400,
        )

    for item in cart["items"]:
        dish = db.get(Dish, item["dish_id"])
        if not dish:
            raise GuardrailViolation("DISH_NOT_FOUND", f"Dish '{item['dish_id']}' not found.", 404)
        validate_dish_for_user(dish, user)

    validate_budget_and_threshold(
        total=cart["total"],
        user_budget=user.budget,
        high_value_approved=high_value_approved,
        budget_override_approved=budget_override_approved,
    )
    return restaurant, cart


def preview_order(
    db: Session,
    user: User,
    high_value_approved: bool = False,
    budget_override_approved: bool = False,
) -> dict[str, Any]:
    restaurant, cart = _validate_cart_rows_for_checkout(
        db,
        user,
        high_value_approved=high_value_approved,
        budget_override_approved=budget_override_approved,
    )

    confirmation_id = secrets.token_urlsafe(32)
    now = _utcnow()
    expires_at = now + timedelta(seconds=settings.CONFIRMATION_TTL_SECONDS)
    cart_hash = _canonical_cart_hash(restaurant.id, cart["items"], cart["total"])

    conf = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_hash=cart_hash,
        items_snapshot=cart["items"],
        subtotal=cart["subtotal"],
        delivery_fee=cart["delivery_fee"],
        total=cart["total"],
        eta_minutes=cart["eta_minutes"],
        high_value_approved=bool(high_value_approved),
        expires_at=expires_at,
        used_at=None,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "expires_in_seconds": settings.CONFIRMATION_TTL_SECONDS,
        "restaurant": cart["restaurant"],
        "items": cart["items"],
        "subtotal": cart["subtotal"],
        "delivery_fee": cart["delivery_fee"],
        "total": cart["total"],
        "eta_minutes": cart["eta_minutes"],
        "delivery_city": user.city,
        "currency": "INR",
        "requires_confirmation": True,
        "confirmation_prompt": "Would you like me to place this order?",
    }


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_approved: bool = False,
    budget_override_approved: bool = False,
) -> dict[str, Any]:
    cid = (confirmation_id or "").strip()
    if not cid:
        raise GuardrailViolation(
            "CONFIRMATION_REQUIRED",
            "A valid confirmation_id from preview_order is required before placing an order.",
            400,
        )

    conf = db.get(OrderConfirmation, cid)
    if not conf:
        raise GuardrailViolation("INVALID_CONFIRMATION", "Invalid confirmation ID.", 400)

    if conf.user_id != user.id:
        raise GuardrailViolation(
            "CONFIRMATION_FORBIDDEN",
            "Confirmation ID does not belong to the authenticated user.",
            403,
        )

    if conf.used_at is not None:
        raise GuardrailViolation(
            "CONFIRMATION_ALREADY_USED",
            "This confirmation ID has already been used.",
            400,
        )

    now = _utcnow()
    if _ensure_aware(conf.expires_at) <= now:
        raise GuardrailViolation(
            "CONFIRMATION_EXPIRED",
            "This confirmation ID has expired. Please run preview_order again.",
            400,
        )

    effective_high_value = bool(high_value_approved or conf.high_value_approved)
    restaurant, cart = _validate_cart_rows_for_checkout(
        db,
        user,
        high_value_approved=effective_high_value,
        budget_override_approved=budget_override_approved,
    )

    current_hash = _canonical_cart_hash(restaurant.id, cart["items"], cart["total"])
    if current_hash != conf.cart_hash:
        raise GuardrailViolation(
            "CART_CHANGED_AFTER_PREVIEW",
            "Your cart changed after preview_order. Please generate a fresh order preview.",
            400,
        )

    # Atomic consumption to prevent concurrent replay attacks
    rows_updated = (
        db.query(OrderConfirmation)
        .filter(
            OrderConfirmation.id == cid,
            OrderConfirmation.user_id == user.id,
            OrderConfirmation.used_at.is_(None),
        )
        .update({"used_at": now}, synchronize_session=False)
    )
    if rows_updated != 1:
        db.rollback()
        raise GuardrailViolation(
            "CONFIRMATION_ALREADY_USED",
            "Confirmation ID was already consumed.",
            400,
        )

    u_lat, u_lng = resolve_user_coords(user.city, user.lat, user.lng)
    order_id = f"ORD-{secrets.token_hex(4).upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=cid,
        status="PLACED",
        items_json=cart["items"],
        subtotal=cart["subtotal"],
        delivery_fee=cart["delivery_fee"],
        total=cart["total"],
        eta_minutes=cart["eta_minutes"],
        delivery_city=user.city,
        delivery_lat=u_lat,
        delivery_lng=u_lng,
        high_value_approved=effective_high_value,
        status_updated_at=now,
    )
    db.add(order)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    db.refresh(order)
    return _serialize_order(order, restaurant.name)


def list_orders(db: Session, user: User) -> list[dict[str, Any]]:
    rows = (
        db.query(Order, Restaurant.name)
        .join(Restaurant, Order.restaurant_id == Restaurant.id)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return [_serialize_order(order, r_name) for order, r_name in rows]


def track_order(db: Session, user: User, order_id: str) -> dict[str, Any]:
    row = (
        db.query(Order, Restaurant.name)
        .join(Restaurant, Order.restaurant_id == Restaurant.id)
        .filter(Order.id == order_id.strip(), Order.user_id == user.id)
        .first()
    )
    if not row:
        raise GuardrailViolation("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", 404)
    order, r_name = row
    return _serialize_order(order, r_name)


def cancel_order(db: Session, user: User, order_id: str) -> dict[str, Any]:
    row = (
        db.query(Order, Restaurant.name)
        .join(Restaurant, Order.restaurant_id == Restaurant.id)
        .filter(Order.id == order_id.strip(), Order.user_id == user.id)
        .first()
    )
    if not row:
        raise GuardrailViolation("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", 404)
    order, r_name = row
    if order.status not in CANCELLABLE_STATUSES:
        raise GuardrailViolation(
            "ORDER_NOT_CANCELLABLE",
            f"Order '{order.id}' cannot be cancelled in status '{order.status}'. Only PLACED or ACCEPTED orders can be cancelled.",
            400,
        )
    now = _utcnow()
    order.status = "CANCELLED"
    order.status_updated_at = now
    db.commit()
    db.refresh(order)
    return _serialize_order(order, r_name)

import uuid

import pytest

from backend import commerce_service as commerce
from backend.agent import process_chat_message
from backend.database import SessionLocal
from backend.models import Dish, User


@pytest.fixture
def user_with_history(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Bengaluru", diet="veg", allergens=[], budget=1000)
        db.add(user)
        db.commit()
        yield db, user


def record_order(db, user, dish_id):
    commerce.add_to_cart(db, user, dish_id)
    preview = commerce.preview_order(db, user)
    commerce.place_order(db, user, preview["confirmation_id"])


def test_usual_uses_frequent_catalogue_dish_and_previews(user_with_history):
    db, user = user_with_history
    dish = db.get(Dish, "D0001")
    record_order(db, user, dish.id)
    record_order(db, user, dish.id)
    result = process_chat_message(db, user, f"Order my usual from {dish.restaurant.name}")
    assert [item["dish_id"] for item in result["cart"]["items"]] == [dish.id]
    assert result["pending_confirmation_id"]
    assert "place_order" not in [call["tool"] for call in result["tool_calls"]]


def test_usual_without_history_or_with_tie_asks_for_dish(user_with_history):
    db, user = user_with_history
    empty = process_chat_message(db, user, "Order my usual")
    assert not empty["cart"]["items"]
    assert "Which dish" in empty["reply"]
    first = db.get(Dish, "D0001")
    second = next(d for d in db.query(Dish).filter(Dish.restaurant_id == first.restaurant_id,
                                                   Dish.veg_type == "veg") if d.id != first.id
                  and d.price <= 500)
    record_order(db, user, first.id)
    record_order(db, user, second.id)
    tied = process_chat_message(db, user, "Order my usual")
    assert not tied["cart"]["items"]
    assert "tied" in tied["reply"]


def test_usual_still_obeys_current_budget(user_with_history):
    db, user = user_with_history
    record_order(db, user, "D0001")
    user.budget = 10
    db.commit()
    result = process_chat_message(db, user, "Order my usual")
    assert not result["cart"]["items"]
    assert "No " in result["reply"]

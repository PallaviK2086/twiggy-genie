from datetime import datetime, timezone
import uuid

import pytest
import re

from backend.agent import MEAL_PATTERNS, _meal_period, process_chat_message
from backend.database import SessionLocal
from backend.models import Dish, User


@pytest.mark.parametrize("hour,minute,period", [
    (1, 0, "breakfast"), (8, 0, "lunch"), (11, 0, "snacks"),
    (14, 0, "dinner"), (19, 0, "snacks"),
])
def test_current_meal_uses_indian_local_time(hour, minute, period):
    now = datetime(2026, 1, 1, hour, minute, tzinfo=timezone.utc)
    assert _meal_period("What should I eat now?", now) == period


@pytest.mark.parametrize("meal", ["breakfast", "lunch", "snacks", "dinner"])
def test_meal_suggestions_use_catalogue_without_cart_changes(client, meal):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="veg", allergens=["peanut"], budget=500)
        db.add(user)
        db.commit()
        result = process_chat_message(db, user, f"Suggest {meal} options")
        dishes = [db.get(Dish, row["dish_id"]) for row in result["recommendations"]]
        assert dishes and all(re.search(MEAL_PATTERNS[meal], d.name, re.I)
                              and d.veg_type == "veg" and "peanut" not in d.allergens
                              and d.restaurant.city == "Mumbai" for d in dishes)
        assert not result["cart"]["items"]


def test_explicit_order_does_not_trigger_meal_suggestions():
    assert _meal_period("Order chicken biryani for dinner") is None


def test_get_me_breakfast_is_a_suggestion(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="veg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        result = process_chat_message(db, user, "Get me breakfast")
        assert result["recommendations"] and not result["cart"]["items"]

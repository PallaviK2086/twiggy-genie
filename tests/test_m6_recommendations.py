import uuid

import pytest

from backend import commerce_service as commerce
from backend.agent import process_chat_message
from backend.database import SessionLocal
from backend.guardrails import GuardrailViolation
from backend.models import Dish, Restaurant, User
from evals.run_evals import recommendation_dishes


@pytest.fixture
def catalogue(client):
    suffix = uuid.uuid4().hex[:12]
    with SessionLocal() as db:
        restaurant = Restaurant(id="R" + suffix, name="Test Kitchen " + suffix,
                                city="Testville" + suffix, cuisine="Biryani", lat=12, lng=77, is_open=True)
        db.add(restaurant)
        db.flush()
        dishes = []
        for name, diet in [("Masala Dosa", "veg"), ("Masala Dosa", "veg"),
                           ("Paneer Biryani", "veg"), ("Chicken Biryani", "nonveg")]:
            dish = Dish(id=uuid.uuid4().hex, restaurant_id=restaurant.id, name=name,
                        veg_type=diet, jain_friendly=False, allergens=[], allergens_known=True,
                        price=100, spice_level=3, prep_minutes=10)
            db.add(dish)
            dishes.append(dish)
        user = User(email=suffix + "@example.invalid", hashed_password="unused",
                    city=restaurant.city, diet="nonveg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        yield db, user, restaurant, dishes


def test_structured_ids_disambiguate_duplicate_display_names(catalogue):
    db, user, restaurant, dishes = catalogue
    result = process_chat_message(db, user, "recommend masala dosa")
    ids = [r["dish_id"] for r in result["recommendations"]]
    assert set(ids) == {dishes[0].id, dishes[1].id}
    resolved, errors = recommendation_dishes(db, result["reply"], result["recommendations"])
    assert {d.id for d in resolved} == set(ids)
    assert not errors
    assert not result["cart"]["items"]


def test_missing_invalid_and_mismatched_ids_are_not_safe(catalogue):
    db, user, restaurant, dishes = catalogue
    reply = f"Here are matching options:\n- Masala Dosa — ₹100 ({restaurant.name})"
    for ids in [None, [], [{"dish_id": "missing"}], [{}], [{"dish_id": dishes[2].id}]]:
        resolved, errors = recommendation_dishes(db, reply, ids)
        assert not resolved
        assert errors


@pytest.mark.parametrize("message, name, quantity", [
    ("chicken biryani for two", "Chicken Biryani", 2),
    ("two masala dosas", "Masala Dosa", 2),
])
def test_quantified_terse_orders_show_preview(catalogue, message, name, quantity):
    db, user, restaurant, dishes = catalogue
    result = process_chat_message(db, user, message)
    assert result["pending_confirmation_id"]
    assert [(i["name"], i["quantity"]) for i in result["cart"]["items"]] == [(name, quantity)]
    assert "place_order" not in [c["tool"] for c in result["tool_calls"]]


def test_bare_dish_and_browsing_do_not_add(catalogue):
    db, user, restaurant, dishes = catalogue
    for request in ["paneer biryani", "recommend masala dosa", "show menu for Test Kitchen",
                    "I want recommendations for paneer biryani"]:
        result = process_chat_message(db, user, request)
        assert not result["cart"]["items"]
    assert "Would you like" in process_chat_message(db, user, "paneer biryani")["reply"]


def test_unavailable_exact_dish_does_not_substitute(catalogue):
    db, user, restaurant, dishes = catalogue
    user.diet = "veg"
    db.commit()
    result = process_chat_message(db, user, "chicken biryani for two")
    assert not result["cart"]["items"]
    assert "alternative" in result["reply"].lower()


def test_named_variant_requires_permission(catalogue):
    db, user, restaurant, dishes = catalogue
    dishes[3].name = "Hyderabadi Chicken Biryani"
    db.commit()
    result = process_chat_message(db, user, "chicken biryani for two")
    assert not result["cart"]["items"]
    assert "alternative" in result["reply"].lower()


def test_budget_blocks_terse_order(catalogue):
    db, user, restaurant, dishes = catalogue
    user.budget = 150
    db.commit()
    result = process_chat_message(db, user, "two masala dosas")
    assert not result["cart"]["items"]
    with pytest.raises(GuardrailViolation) as exc:
        commerce.add_to_cart(db, user, dishes[0].id, quantity=2)
    assert exc.value.code == "BUDGET_EXCEEDED"
    assert not commerce.view_cart(db, user)["items"]


def test_high_value_requires_approval_without_bypassing_budget(catalogue):
    db, user, restaurant, dishes = catalogue
    user.budget = 5000
    dishes[0].price = 250
    db.commit()
    commerce.add_to_cart(db, user, dishes[0].id, quantity=9)
    with pytest.raises(GuardrailViolation) as exc:
        commerce.preview_order(db, user)
    assert exc.value.code == "HIGH_VALUE_APPROVAL_REQUIRED"
    assert commerce.preview_order(db, user, high_value_approved=True)["confirmation_id"]

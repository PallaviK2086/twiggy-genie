import uuid

import pytest

from backend import commerce_service as commerce
from backend.agent import process_chat_message
from backend.database import SessionLocal
from backend.models import Dish, User


@pytest.fixture
def food_user(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Bengaluru", diet="nonveg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        yield db, user


def recommended(db, result):
    return [db.get(Dish, row["dish_id"]) for row in result["recommendations"]]


@pytest.mark.parametrize("message, diet, term", [
    ("non-veg spicy items under 400", "nonveg", None),
    ("sea food and non-veg", "nonveg", "seafood"),
    ("non-veg items", "nonveg", None),
    ("mutton items", "nonveg", "mutton"),
    ("chicken items", "nonveg", "chicken"),
    ("vegetarian dishes", "veg", None),
])
def test_food_categories_use_profile_city(food_user, message, diet, term):
    db, user = food_user
    if term in {"seafood", "mutton"}:
        user.city = "Mumbai"
        db.commit()
    result = process_chat_message(db, user, message)
    dishes = recommended(db, result)
    assert dishes
    assert all(d.veg_type == diet and d.restaurant.city == user.city for d in dishes)
    if term == "seafood":
        assert all(any(word in d.name.lower() for word in ("fish", "prawn", "crab", "shrimp")) for d in dishes)
    elif term:
        assert all(term in d.name.lower() for d in dishes)
    if "spicy" in message:
        assert all(d.spice_level >= 3 and d.price <= 400 for d in dishes)
    assert not result["cart"]["items"]


def test_changed_diet_retains_other_temporary_constraints(food_user):
    db, user = food_user
    first = process_chat_message(db, user, "Find spicy vegetarian food under ₹300, no peanuts.")
    second = process_chat_message(db, user, "Show me non-veg options instead.", first["session_id"])
    dishes = recommended(db, second)
    assert dishes
    assert all(d.veg_type == "nonveg" and d.spice_level >= 3 and d.allergens_known
               and "peanut" not in d.allergens and d.price <= 300 for d in dishes)
    db.refresh(user)
    assert user.diet == "nonveg" and user.allergens == []
    assert not second["cart"]["items"]


def test_category_change_replaces_previous_food_term(food_user):
    db, user = food_user
    user.city = "Mumbai"
    db.commit()
    first = process_chat_message(db, user, "Find spicy chicken under ₹400")
    second = process_chat_message(db, user, "Show mutton instead", first["session_id"])
    dishes = recommended(db, second)
    assert dishes and all("mutton" in d.name.lower() and d.spice_level >= 3
                          and d.price <= 400 for d in dishes)


def test_unknown_allergens_and_budget_are_filtered(food_user):
    db, user = food_user
    original = db.get(Dish, "D0001")
    unknown = Dish(id=uuid.uuid4().hex, restaurant_id=original.restaurant_id,
                   name="Unknown Chicken", veg_type="nonveg", allergens=[],
                   allergens_known=False, price=50, spice_level=4, rating=5)
    db.add(unknown)
    db.commit()
    result = process_chat_message(db, user, "Recommend spicy chicken under ₹400 without peanuts")
    dishes = recommended(db, result)
    assert dishes and all(d.id != unknown.id and d.allergens_known and "peanut" not in d.allergens
                          and d.price <= 400 and d.spice_level >= 3 for d in dishes)


def test_eta_and_profile_restrictions_are_independent(food_user):
    db, user = food_user
    result = process_chat_message(db, user, "Find spicy chicken within 60 minutes under ₹400")
    dishes = recommended(db, result)
    assert dishes
    for dish in dishes:
        menu = commerce.get_menu(db, dish.restaurant_id, user=user, max_eta=60)
        assert dish.id in {entry["id"] for entry in menu["dishes"]}
    user.diet = "veg"
    db.commit()
    blocked = process_chat_message(db, user, "Show non-veg items")
    assert not blocked["recommendations"]
    db.refresh(user)
    assert user.diet == "veg"


def test_explicit_city_is_retained_only_in_conversation(food_user):
    db, user = food_user
    first = process_chat_message(db, user, "Find mutton in Mumbai")
    second = process_chat_message(db, user, "Show spicy options", first["session_id"])
    dishes = recommended(db, second)
    assert dishes and all(d.restaurant.city == "Mumbai" for d in dishes)
    db.refresh(user)
    assert user.city == "Bengaluru"


def test_cart_conflict_requires_explicit_replacement(food_user):
    db, user = food_user
    user.city = "Mumbai"
    db.commit()
    before = commerce.add_to_cart(db, user, "D0001")
    result = process_chat_message(db, user, "Order chicken biryani")
    assert result["cart"] == before
    assert "conflict" in result["reply"].lower()
    assert "replace" in result["reply"].lower()
    browse = process_chat_message(db, user, "Show chicken options", result["session_id"])
    assert browse["cart"] == before


@pytest.mark.parametrize("message", ["sea food and non-veg", "mutton items"])
def test_unavailable_in_profile_city_is_not_a_city_question(food_user, message):
    db, user = food_user
    result = process_chat_message(db, user, message)
    assert "No matching" in result["reply"] and user.city in result["reply"]
    assert not result["recommendations"] and not result["cart"]["items"]


@pytest.mark.parametrize("message", ["non-veg biryani", "non veg biryani", "nonvegetarian biryani"])
def test_nonveg_biryani_is_not_parsed_as_veg_biryani(food_user, message):
    db, user = food_user
    user.city = "Mumbai"
    db.commit()
    result = process_chat_message(db, user, message)
    dishes = recommended(db, result)
    assert dishes and all(d.veg_type == "nonveg" and "biryani" in d.name.lower() for d in dishes)


@pytest.mark.parametrize("message", ["non-veg items", "mutton items", "sea food and non-veg"])
def test_food_categories_use_catalogue_path_with_llm_enabled(food_user, monkeypatch, message):
    from backend import agent

    db, user = food_user
    monkeypatch.setattr(agent, "_active_llm_provider", lambda: "openai")
    monkeypatch.setattr(agent, "_run_openai_agent", lambda *args: pytest.fail("Unexpected LLM path"))
    result = process_chat_message(db, user, message)
    assert result["provider"] == "deterministic"
    assert "Which city" not in result["reply"]

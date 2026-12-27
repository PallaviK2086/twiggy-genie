import uuid

import pytest

from backend.agent import _parse_constraints, _projected_total, process_chat_message
from backend.database import SessionLocal
from backend.guardrails import is_dish_allergen_safe
from backend.models import Dish, User


@pytest.fixture
def mumbai_user(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="nonveg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        yield db, user


@pytest.mark.parametrize("word, term", [
    ("sea food", "seafood"), ("fish", "fish"), ("prawns", "prawn"),
    ("shrimp", "shrimp"), ("crab", "crab"), ("lobster", "lobster"),
    ("squid", "squid"), ("oysters", "oyster"),
])
def test_seafood_terms_are_recognized(word, term):
    parsed = _parse_constraints(f"Show me {word} instead")
    assert parsed["food_terms"] == [term]
    assert parsed["diet_mode"] == "nonveg"


@pytest.mark.parametrize("word", ["fish", "prawns", "crab"])
def test_specific_seafood_matches_seeded_catalogue(mumbai_user, word):
    db, user = mumbai_user
    result = process_chat_message(db, user, f"Show me {word}")
    dishes = [db.get(Dish, item["dish_id"]) for item in result["recommendations"]]
    assert dishes
    stem = word.rstrip("s")
    assert all(stem in d.name.lower() and d.veg_type == "nonveg"
               and d.restaurant.city == "Mumbai" for d in dishes)


@pytest.mark.parametrize("word", ["shrimp", "lobster"])
def test_unavailable_seafood_is_not_substituted(mumbai_user, word):
    db, user = mumbai_user
    result = process_chat_message(db, user, f"Show me {word}")
    assert not result["recommendations"]
    assert "No matching" in result["reply"]
    assert not result["cart"]["items"]


def test_category_change_retains_city_budget_and_spice(mumbai_user):
    db, user = mumbai_user
    first = process_chat_message(db, user, "Find spicy chicken biryani under 400 in Mumbai")
    second = process_chat_message(db, user, "Show me seafood instead", first["session_id"])
    dishes = [db.get(Dish, item["dish_id"]) for item in second["recommendations"]]
    assert dishes
    assert all(d.restaurant.city == "Mumbai" and d.veg_type == "nonveg"
               and d.spice_level >= 3 and _projected_total(d.price) <= 400 for d in dishes)
    assert not second["cart"]["items"]


def test_category_change_keeps_allergen_exclusions(mumbai_user):
    db, user = mumbai_user
    first = process_chat_message(db, user, "Find spicy chicken under 400 without shellfish")
    second = process_chat_message(db, user, "Show me crab instead", first["session_id"])
    assert not second["recommendations"]
    assert "No matching" in second["reply"]
    assert not second["cart"]["items"]


def test_excluded_seafood_is_not_a_positive_category():
    parsed = _parse_constraints("Find chicken without prawns or crab")
    assert parsed["food_terms"] == ["chicken"]
    assert "shellfish" in parsed["extra_allergens"]


def test_named_fish_is_rejected_for_fish_exclusion_even_if_untagged(mumbai_user):
    db, _ = mumbai_user
    dish = db.get(Dish, "D0790")
    assert dish.name == "Fish Fry (Combo)"
    assert "fish" not in dish.allergens
    assert not is_dish_allergen_safe(dish, ["fish"])[0]

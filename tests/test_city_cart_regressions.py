import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.agent import process_chat_message
from backend import commerce_service as commerce
from backend.database import Base
from backend.guardrails import GuardrailViolation
from backend.models import Dish, Restaurant, User


@pytest.fixture
def db_user():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            Restaurant(id="R1", name="Dosa House", city="Hyderabad", cuisine="South Indian",
                       lat=17.38, lng=78.48, is_open=True),
            Restaurant(id="R2", name="Coastal Cafe", city="Chennai", cuisine="South Indian",
                       lat=13.08, lng=80.27, is_open=True),
        ])
        db.flush()
        for did, rid, name, price, veg, allergens in [
            ("D1", "R1", "Plain Dosa", 260, "veg", []),
            ("D2", "R1", "Butter Dosa", 300, "veg", ["dairy"]),
            ("D3", "R1", "Peanut Dosa", 100, "veg", ["peanut"]),
            ("D4", "R1", "Egg Dosa", 100, "egg", []),
            ("D5", "R2", "Chennai Dosa", 200, "veg", []),
        ]:
            db.add(Dish(id=did, restaurant_id=rid, name=name, price=price,
                        veg_type=veg, allergens=allergens, allergens_known=True))
        user = User(email="test@example.invalid", hashed_password="unused",
                    city="Hyderabad", budget=500, diet="veg", allergens=["dairy", "peanut"])
        db.add(user)
        db.commit()
        yield db, user
    engine.dispose()


def test_city_override_and_unsupported_city(db_user):
    db, user = db_user
    first = process_chat_message(db, user, "Find restaurants in Ongole")
    assert "Ongole" in first["reply"]
    assert not first["cart"]["items"]
    assert all(t["args"].get("city") != "Hyderabad" for t in first["tool_calls"]
               if t["tool"] == "search_restaurants")
    second = process_chat_message(db, user, "Show restaurants in Chennai")
    assert "Chennai" in second["reply"]
    db.refresh(user)
    assert user.city == "Hyderabad"


def test_budget_rejection_preserves_cart_and_quantity(db_user):
    db, user = db_user
    before = commerce.add_to_cart(db, user, "D1")
    with pytest.raises(GuardrailViolation, match="exceeds"):
        commerce.add_to_cart(db, user, "D1")
    assert commerce.view_cart(db, user) == before
    with pytest.raises(GuardrailViolation, match="exceeds"):
        commerce.update_cart_item(db, user, before["items"][0]["id"], 2)
    assert commerce.view_cart(db, user) == before


def test_menu_browse_and_repeat_do_not_mutate(db_user):
    db, user = db_user
    result = process_chat_message(db, user, "Show the menu from Dosa House")
    assert "get_menu" in [t["tool"] for t in result["tool_calls"]]
    assert "add_to_cart" not in [t["tool"] for t in result["tool_calls"]]
    assert not result["cart"]["items"]
    first = process_chat_message(db, user, "Order plain dosa")
    second = process_chat_message(db, user, "Order plain dosa", first["session_id"])
    assert second["cart"]["items"] == first["cart"]["items"]


def test_diet_and_request_exclusions(db_user):
    db, user = db_user
    for did in ("D2", "D3", "D4"):
        with pytest.raises(GuardrailViolation):
            commerce.add_to_cart(db, user, did)
    user.allergens = []
    db.commit()
    first = process_chat_message(db, user, "Show menu from Dosa House without dairy")
    second = process_chat_message(db, user, "Order butter dosa", first["session_id"])
    assert not second["cart"]["items"]


def test_replacement_and_budget_approval(db_user):
    db, user = db_user
    before = commerce.add_to_cart(db, user, "D1")
    with pytest.raises(GuardrailViolation):
        commerce.add_to_cart(db, user, "D5")
    assert commerce.view_cart(db, user) == before
    with pytest.raises(GuardrailViolation):
        commerce.add_to_cart(db, user, "D1", quantity=3, replace_cart=True)
    assert commerce.view_cart(db, user) == before
    changed = commerce.add_to_cart(db, user, "D5", replace_cart=True)
    assert [i["dish_id"] for i in changed["items"]] == ["D5"]


def test_over_budget_change_requires_approval(db_user):
    db, user = db_user
    before = commerce.add_to_cart(db, user, "D1")
    user.budget = 300
    db.commit()
    result = process_chat_message(db, user, "Make it two")
    assert result["cart"] == before
    assert "approve" in result["reply"].lower()
    declined = process_chat_message(db, user, "No", result["session_id"])
    assert declined["cart"] == before
    retry = process_chat_message(db, user, "Make it two", result["session_id"])
    approved = process_chat_message(db, user, "Yes", retry["session_id"])
    assert approved["cart"]["items"][0]["quantity"] == 2
    assert approved["pending_confirmation_id"]

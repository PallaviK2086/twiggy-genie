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


def test_cart_operations_are_traced_once(db_user):
    db, user = db_user
    result = process_chat_message(db, user, "Order plain dosa")
    names = [call["tool"] for call in result["tool_calls"]]
    assert names.count("view_cart") == 1
    assert names.count("add_to_cart") == 1
    assert names.count("preview_order") == 1
    assert result["cart"]["items"][0]["dish_id"] == "D1"


def test_spice_range_filters_candidates(db_user, monkeypatch):
    from backend import mcp_tools

    db, user = db_user
    db.get(Dish, "D1").spice_level = 1
    db.add(Dish(id="D6", restaurant_id="R1", name="Medium Dosa", price=200,
                veg_type="veg", allergens=[], allergens_known=True, spice_level=3, rating=4))
    db.add(Dish(id="D7", restaurant_id="R1", name="Fiery Dosa", price=200,
                veg_type="veg", allergens=[], allergens_known=True, spice_level=5, rating=5))
    db.commit()
    original = mcp_tools.tool_get_menu

    def broad_menu(db, user, **kwargs):
        assert kwargs["min_spice"] == 3
        assert kwargs["max_spice"] == 4
        # Exercise candidate filtering even if a menu provider returns extra dishes.
        return original(db, user, **{**kwargs, "min_spice": None, "max_spice": None})

    monkeypatch.setattr(mcp_tools, "tool_get_menu", broad_menu)
    result = process_chat_message(db, user, "Order dosa with spice between 3 and 4")
    assert [item["dish_id"] for item in result["cart"]["items"]] == ["D6"]


def test_nonveg_profile_respects_request_without_mutating_cart(db_user):
    db, user = db_user
    user.diet = "nonveg"
    user.allergens = []
    for did, name, price, veg, allergens, spice in [
        ("D6", "Spicy Vegetable Bowl", 150, "veg", [], 4),
        ("D7", "Cream Bowl", 120, "veg", ["dairy"], 5),
        ("D8", "Nut Bowl", 120, "veg", ["peanut"], 5),
        ("D9", "Chicken Kathi Roll", 120, "nonveg", [], 5),
        ("D10", "Costly Bowl", 210, "veg", [], 5),
        ("D11", "Mild Bowl", 120, "veg", [], 2),
    ]:
        db.add(Dish(id=did, restaurant_id="R1", name=name, price=price,
                    veg_type=veg, allergens=allergens, allergens_known=True, spice_level=spice))
    db.commit()
    before = commerce.add_to_cart(db, user, "D1")
    result = process_chat_message(
        db, user, "I'm vegetarian. Find a very spicy dish under \u20b9200. "
                  "Exclude peanuts and dairy. I only want recommendations."
    )
    assert "Spicy Vegetable Bowl" in result["reply"]
    for name in ("Cream Bowl", "Nut Bowl", "Chicken Kathi Roll", "Costly Bowl", "Mild Bowl"):
        assert name not in result["reply"]
    assert result["cart"] == before
    calls = result["tool_calls"]
    search = next(c["args"] for c in calls if c["tool"] == "search_restaurants")
    assert search["veg_only"] is True
    assert set(search["exclude_allergens"]) == {"peanut", "dairy"}
    assert search["min_spice"] == 4
    assert not any(c["tool"] == "add_to_cart" for c in calls)
    db.refresh(user)
    assert user.diet == "nonveg"


def test_direct_mcp_search_combines_profile_and_request_filters(db_user):
    from backend.mcp_tools import tool_search_restaurants

    db, user = db_user
    user.diet = "nonveg"
    user.allergens = ["gluten"]
    db.get(Dish, "D1").spice_level = 4
    db.commit()
    result = tool_search_restaurants(db, user, city="Hyderabad", veg_only=True,
                                    exclude_allergens=["peanuts", "dairy"], min_spice=4, max_price=280)
    assert result["ok"]
    dishes = [d for r in result["restaurants"] for d in r["sample_dishes"]]
    assert dishes
    assert all(d["veg_type"] == "veg" and d["spice_level"] >= 4 and d["price"] <= 280
               and not set(d["allergens"]) & {"peanut", "dairy", "gluten"} for d in dishes)


def test_quantity_edit_respects_temporary_allergen_exclusion(db_user):
    db, user = db_user
    user.allergens = []
    db.commit()
    before = commerce.add_to_cart(db, user, "D2")
    first = process_chat_message(db, user, "Show menu from Dosa House without dairy")
    result = process_chat_message(db, user, "Make it two", first["session_id"])
    assert "dairy" in result["reply"].lower()
    assert result["cart"] == before
    assert commerce.view_cart(db, user) == before


def test_quantity_edit_respects_temporary_vegetarian_request(db_user):
    db, user = db_user
    user.diet = "nonveg"
    user.allergens = []
    db.add(Dish(id="D8", restaurant_id="R1", name="Chicken Dosa", price=100,
                veg_type="nonveg", allergens=[], allergens_known=True))
    db.commit()
    before = commerce.add_to_cart(db, user, "D8")
    first = process_chat_message(db, user, "Recommend vegetarian dishes")
    result = process_chat_message(db, user, "Make it two", first["session_id"])
    assert "diet" in result["reply"].lower()
    assert commerce.view_cart(db, user) == before


def test_quantity_edit_allows_compatible_dish(db_user):
    db, user = db_user
    user.budget = 1000
    db.commit()
    before = commerce.add_to_cart(db, user, "D1")
    first = process_chat_message(db, user, "Show menu from Dosa House without dairy")
    result = process_chat_message(db, user, "Make it two", first["session_id"])
    assert result["cart"]["items"][0]["quantity"] == 2
    assert result["cart"]["items"][0]["dish_id"] == before["items"][0]["dish_id"]


def test_suggested_replacement_rechecks_temporary_exclusions(db_user):
    from backend.models import ChatSession

    db, user = db_user
    user.allergens = []
    db.commit()
    before = commerce.add_to_cart(db, user, "D1")
    first = process_chat_message(db, user, "Show menu from Dosa House without dairy")
    session = db.get(ChatSession, first["session_id"])
    session.memory_json = {**session.memory_json, "suggested_swap": {
        "item_id": before["items"][0]["id"], "dish_id": "D2", "quantity": 1,
    }}
    db.commit()
    result = process_chat_message(db, user, "Yes", first["session_id"])
    assert "dairy" in result["reply"].lower()
    assert commerce.view_cart(db, user) == before

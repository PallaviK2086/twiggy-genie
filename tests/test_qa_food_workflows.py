import uuid

import pytest

from backend import commerce_service as commerce, mcp_tools
from backend.agent import process_chat_message
from backend.database import SessionLocal
from backend.eta import compute_delivery_fee
from backend.models import Dish, Restaurant, User


@pytest.fixture
def qa_user(client):
    with SessionLocal() as db:
        user = User(email=f"qa-{uuid.uuid4().hex}@example.invalid", hashed_password="unused",
                    city="Delhi", diet="nonveg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        yield db, user


@pytest.mark.parametrize("diet", ["veg", "nonveg", "jain", "eggetarian"])
def test_seeded_search_matches_dish_metadata(qa_user, diet):
    db, user = qa_user
    user.diet = diet
    user.allergens = ["peanut", "dairy"]
    db.commit()
    expected = set()
    for dish, restaurant in db.query(Dish, Restaurant).join(Restaurant).filter(
        Restaurant.city == "Delhi", Restaurant.is_open.is_(True)
    ):
        allowed = (diet == "nonveg" or
                   diet == "veg" and dish.veg_type == "veg" or
                   diet == "jain" and dish.veg_type == "veg" and dish.jain_friendly or
                   diet == "eggetarian" and dish.veg_type in {"veg", "egg"})
        if (allowed and dish.allergens_known and not set(dish.allergens) & {"peanut", "dairy"}
                and dish.spice_level >= 3 and dish.price <= 200):
            expected.add(restaurant.id)
    result = mcp_tools.tool_search_restaurants(db, user, city="Delhi", min_spice=3,
                                               max_price=200, limit=120)
    assert result["ok"]
    assert {r["id"] for r in result["restaurants"]} == expected


@pytest.mark.parametrize("city", ["Delhi", "Mumbai", "Pune", "Bengaluru", "Chennai", "Hyderabad"])
def test_delivered_budget_and_read_only_recommendations(qa_user, city):
    db, user = qa_user
    user.city = city
    db.commit()
    expected = [
        d for d, r in db.query(Dish, Restaurant).join(Restaurant).filter(
            Restaurant.city == city, Restaurant.is_open.is_(True))
        if d.veg_type == "veg" and d.allergens_known
        and not set(d.allergens) & {"peanut", "dairy"} and d.spice_level >= 4
        and d.price + compute_delivery_fee(d.price) <= 200
    ]
    result = process_chat_message(
        db, user, "I'm vegetarian. Find a very spicy dish under \u20b9200. "
                  "Exclude peanuts and dairy. I only want recommendations.")
    assert not result["cart"]["items"]
    assert not any(t["tool"] in {"add_to_cart", "place_order"} for t in result["tool_calls"])
    if expected:
        assert "Here are matching options" in result["reply"]
        assert any(t["tool"] == "get_menu" for t in result["tool_calls"])
    else:
        assert "No matching" in result["reply"]


def test_cart_recalculation_and_replacement(qa_user):
    db, user = qa_user
    user.budget = 5000
    db.commit()
    dishes = db.query(Dish).join(Restaurant).filter(
        Restaurant.is_open.is_(True), Dish.price < 500).all()
    first = dishes[0]
    second = next(d for d in dishes if d.restaurant_id == first.restaurant_id and d.id != first.id)
    other = next(d for d in dishes if d.restaurant_id != first.restaurant_id)
    cart = commerce.add_to_cart(db, user, first.id)
    cart = commerce.add_to_cart(db, user, second.id)
    assert cart["subtotal"] == first.price + second.price
    item = next(i for i in cart["items"] if i["dish_id"] == first.id)
    cart = commerce.update_cart_item(db, user, item["id"], 2)
    assert cart["total"] == 2 * first.price + second.price + compute_delivery_fee(cart["subtotal"])
    cart = commerce.update_cart_item(db, user, item["id"], 1)
    cart = commerce.remove_cart_item(db, user, item["id"])
    assert cart["subtotal"] == second.price
    cart = commerce.add_to_cart(db, user, other.id, replace_cart=True)
    assert [(i["dish_id"], i["quantity"]) for i in cart["items"]] == [(other.id, 1)]

import uuid

from backend import mcp_tools
from backend.agent import process_chat_message, unique_recommendations
from backend.database import SessionLocal
from backend.models import User


def test_repeated_identity_keeps_first_occurrence():
    first = {"id": "D1", "restaurant_id": "R1", "name": "Biryani", "price": 231}
    second = dict(first)
    other = {"id": "D2", "restaurant_id": "R1", "name": "Biryani", "price": 184}
    assert unique_recommendations([first, second, other, first]) == [first, other]


def test_variants_restaurants_and_prices_remain_distinct():
    dishes = [
        {"id": "D1", "restaurant_id": "R1", "name": "Biryani", "price": 231},
        {"id": "D2", "restaurant_id": "R1", "name": "Biryani (Regular)", "price": 231},
        {"id": "D3", "restaurant_id": "R1", "name": "Biryani (Special)", "price": 184},
        {"id": "D4", "restaurant_id": "R1", "name": "Biryani (Large)", "price": 300},
        {"id": "D5", "restaurant_id": "R2", "name": "Biryani", "price": 231},
        {"id": "D6", "restaurant_id": "R1", "name": "Biryani", "price": 184},
    ]
    assert unique_recommendations(dishes) == dishes


def test_recommendations_deduplicate_before_limit_without_cart_changes(client, monkeypatch):
    original = mcp_tools.tool_get_menu

    def repeated_menu(*args, **kwargs):
        result = original(*args, **kwargs)
        result["dishes"] = [entry for dish in result.get("dishes", []) for entry in (dish, dict(dish))]
        return result

    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="nonveg", allergens=["peanut"], budget=500)
        db.add(user)
        db.commit()
        baseline = process_chat_message(db, user, "Recommend spicy chicken under ₹400")
        monkeypatch.setattr(mcp_tools, "tool_get_menu", repeated_menu)
        repeated = process_chat_message(db, user, "Recommend spicy chicken under ₹400")
        assert baseline["recommendations"]
        assert repeated["recommendations"] == baseline["recommendations"]
        assert repeated["reply"] == baseline["reply"]
        assert not repeated["cart"]["items"]

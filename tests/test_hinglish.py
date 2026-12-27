import uuid

from backend.agent import _normalize_hinglish, _parse_constraints, process_chat_message
from backend.database import SessionLocal
from backend.models import Dish, User


def test_hinglish_browsing_preserves_constraints(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="nonveg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        result = process_chat_message(db, user, "Mujhe teekha chicken 400 se kam bina moongfali ke dikhao")
        dishes = [db.get(Dish, row["dish_id"]) for row in result["recommendations"]]
        assert dishes and all(d.spice_level >= 3 and d.price <= 400
                              and "peanut" not in d.allergens for d in dishes)
        assert not result["cart"]["items"]


def test_hinglish_order_shows_preview(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="nonveg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        result = process_chat_message(db, user, "Chicken biryani order karo")
        assert result["cart"]["items"] and result["pending_confirmation_id"]
        assert "place_order" not in [call["tool"] for call in result["tool_calls"]]


def test_unknown_hinglish_exclusion_requires_clarification(client):
    with SessionLocal() as db:
        user = User(email=uuid.uuid4().hex + "@example.invalid", hashed_password="unused",
                    city="Mumbai", diet="veg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        result = process_chat_message(db, user, "Mujhe dosa bina pyaz ke chahiye")
        assert "English" in result["reply"]
        assert not result["cart"]["items"]


def test_hinglish_diet_and_budget():
    parsed = _parse_constraints(_normalize_hinglish("Shakahari khana 300 se kam dikhao"))
    assert parsed["diet_mode"] == "veg" and parsed["max_total"] == 300

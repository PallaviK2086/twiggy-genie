import uuid

from backend import commerce_service as commerce
from backend.database import SessionLocal
from backend.models import CartItem, Order, User


def test_m3_successful_order_workflow(client):
    # The client fixture initializes the isolated temporary SQLite database.
    with SessionLocal() as db:
        user = User(email=f"m3-{uuid.uuid4().hex}@example.invalid",
                    hashed_password="unused-test-placeholder",
                    city="Bengaluru", diet="veg", allergens=[], budget=500)
        db.add(user)
        db.commit()
        user_id = user.id
        cart = commerce.add_to_cart(db, user, "D0001", quantity=1)
        assert len(cart["items"]) == 1
        preview = commerce.preview_order(db, user)
        assert bool(preview.get("confirmation_id"))
        placed = commerce.place_order(db, user, preview["confirmation_id"])
        order_id = placed["id"]

    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assert order is not None
        assert order.user_id == user_id
        assert order.total == preview["total"]
        assert db.query(CartItem).filter(CartItem.user_id == user_id).count() == 0
        assert db.query(Order).filter(Order.user_id == user_id).count() == 1

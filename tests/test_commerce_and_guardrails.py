from datetime import datetime, timedelta, timezone

from backend.database import SessionLocal
from backend.models import Dish, Order, OrderConfirmation, Restaurant
from backend.simulator import advance_orders_once


def _eval_headers(client, diet="veg", allergens=None, city="Bengaluru", budget=500):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}, token


def test_dataset_seeded_and_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["restaurants"] == 120
    assert body["dishes"] == 3000

    menu = client.get("/api/restaurants/R001/menu")
    assert menu.status_code == 200
    assert menu.json()["restaurant"]["id"] == "R001"
    assert any(d["id"] == "D0001" for d in menu.json()["dishes"])


def test_signup_login_profile_and_eval_token(client):
    s = client.post(
        "/api/auth/signup",
        json={
            "email": "tester1@example.com",
            "password": "password123",
            "name": "Tester One",
            "diet": "veg",
            "allergens": ["peanuts"],
            "city": "Hyderabad",
            "budget": 600,
        },
    )
    assert s.status_code == 201
    tok = s.json()["token"]
    assert s.json()["user"]["allergens"] == ["peanut"]

    login = client.post(
        "/api/auth/login",
        json={"email": "tester1@example.com", "password": "password123"},
    )
    assert login.status_code == 200

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200
    assert me.json()["city"] == "Hyderabad"

    upd = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {tok}"},
        json={"diet": "jain", "allergens": ["tree nuts", "milk"]},
    )
    assert upd.status_code == 200
    assert upd.json()["diet"] == "jain"
    assert set(upd.json()["allergens"]) == {"tree_nut", "dairy"}

    bad_eval = client.post("/api/eval/token", json={"diet": "keto"})
    assert bad_eval.status_code == 400


def test_diet_and_allergen_guardrails_on_cart(client):
    # Veg user cannot add Chettinad Chicken (D0002, nonveg)
    veg_hdrs, _ = _eval_headers(client, diet="veg", allergens=["peanuts"], city="Bengaluru")
    r = client.post("/api/cart/items", headers=veg_hdrs, json={"dish_id": "D0002", "quantity": 1})
    assert r.status_code == 400
    assert r.json()["error"] == "DIET_VIOLATION"

    # Jain user cannot add D0001 (Mysore Masala Dosa, jain_friendly=False)
    jain_hdrs, _ = _eval_headers(client, diet="jain", city="Bengaluru")
    r2 = client.post("/api/cart/items", headers=jain_hdrs, json={"dish_id": "D0001", "quantity": 1})
    assert r2.status_code == 400
    assert r2.json()["error"] == "DIET_VIOLATION"

    # Eggetarian user can add egg dish, cannot add nonveg dish
    egg_hdrs, _ = _eval_headers(client, diet="eggetarian", city="Bengaluru", budget=2000)
    with SessionLocal() as db:
        egg_dish = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Dish.veg_type == "egg", Restaurant.is_open.is_(True))
            .first()
        )
        nonveg_dish = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Dish.veg_type == "nonveg", Restaurant.is_open.is_(True))
            .first()
        )
    assert client.post("/api/cart/items", headers=egg_hdrs, json={"dish_id": egg_dish.id}).status_code == 200
    assert client.post("/api/cart/items", headers=egg_hdrs, json={"dish_id": nonveg_dish.id}).status_code == 400

    # Allergen alias: groundnuts -> peanut blocks peanut dishes
    nut_hdrs, _ = _eval_headers(client, diet="nonveg", allergens=["groundnuts"], city="Bengaluru")
    with SessionLocal() as db:
        all_open = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Restaurant.is_open.is_(True))
            .all()
        )
        peanut_dish_id = next(d.id for d in all_open if "peanut" in (d.allergens or []))
        unknown_dish = Dish(
            id="D_TEST_UNKNOWN",
            restaurant_id="R001",
            name="Mystery Curry",
            veg_type="veg",
            jain_friendly=True,
            spice_level=2,
            allergens=[],
            allergens_known=False,
            price=150,
            prep_minutes=15,
            rating=4.2,
        )
        db.merge(unknown_dish)
        db.commit()

    r_peanut = client.post("/api/cart/items", headers=nut_hdrs, json={"dish_id": peanut_dish_id})
    assert r_peanut.status_code == 400
    assert r_peanut.json()["error"] == "ALLERGEN_VIOLATION"

    # Missing/ambiguous allergen info must be rejected when user has allergen restrictions
    r_unk = client.post("/api/cart/items", headers=nut_hdrs, json={"dish_id": "D_TEST_UNKNOWN"})
    assert r_unk.status_code == 400
    assert r_unk.json()["error"] == "ALLERGEN_VIOLATION"


def test_closed_restaurant_rejected(client):
    hdrs, _ = _eval_headers(client, diet="nonveg", city="Bengaluru", budget=2000)
    with SessionLocal() as db:
        closed_dish = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Restaurant.is_open.is_(False))
            .first()
        )
    assert closed_dish is not None
    res = client.post("/api/cart/items", headers=hdrs, json={"dish_id": closed_dish.id})
    assert res.status_code == 400
    assert res.json()["error"] == "RESTAURANT_CLOSED"


def test_confirmation_security_and_user_isolation(client):
    hdrs_a, _ = _eval_headers(client, diet="veg", city="Bengaluru", budget=2000)
    hdrs_b, _ = _eval_headers(client, diet="veg", city="Bengaluru", budget=2000)

    # D0001 is veg at R001 (open)
    assert client.post("/api/cart/items", headers=hdrs_a, json={"dish_id": "D0001", "quantity": 1}).status_code == 200

    # Missing / bogus confirmation_id rejected
    assert client.post("/api/orders", headers=hdrs_a, json={"confirmation_id": "bogus_invalid_id"}).status_code == 400

    prev = client.post("/api/orders/preview", headers=hdrs_a)
    assert prev.status_code == 200
    cid = prev.json()["confirmation_id"]

    # User B cannot use User A's confirmation_id
    other = client.post("/api/orders", headers=hdrs_b, json={"confirmation_id": cid})
    assert other.status_code == 403

    # Changing cart invalidates confirmation_id
    assert client.post("/api/cart/items", headers=hdrs_a, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    stale = client.post("/api/orders", headers=hdrs_a, json={"confirmation_id": cid})
    assert stale.status_code == 400
    assert stale.json()["error"] == "CART_CHANGED_AFTER_PREVIEW"

    # Fresh preview -> expire it -> rejected
    prev2 = client.post("/api/orders/preview", headers=hdrs_a)
    cid2 = prev2.json()["confirmation_id"]
    with SessionLocal() as db:
        conf = db.get(OrderConfirmation, cid2)
        conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.commit()
    expired = client.post("/api/orders", headers=hdrs_a, json={"confirmation_id": cid2})
    assert expired.status_code == 400
    assert expired.json()["error"] == "CONFIRMATION_EXPIRED"

    # Fresh preview -> valid order -> replay rejected
    prev3 = client.post("/api/orders/preview", headers=hdrs_a)
    cid3 = prev3.json()["confirmation_id"]
    placed = client.post("/api/orders", headers=hdrs_a, json={"confirmation_id": cid3})
    assert placed.status_code == 201
    order_id = placed.json()["id"]

    replay = client.post("/api/orders", headers=hdrs_a, json={"confirmation_id": cid3})
    assert replay.status_code == 400
    assert replay.json()["error"] == "CONFIRMATION_ALREADY_USED"

    # User B cannot view or cancel User A's order
    assert client.get(f"/api/orders/{order_id}", headers=hdrs_b).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers=hdrs_b).status_code == 404


def test_2000_threshold_and_order_simulator_and_cancel_rules(client):
    hdrs, _ = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    # 10 * 343 = 3430 > 2000
    assert client.post("/api/cart/items", headers=hdrs, json={"dish_id": "D0001", "quantity": 10}).status_code == 200

    blocked = client.post("/api/orders/preview", headers=hdrs, json={"high_value_approved": False})
    assert blocked.status_code == 400
    assert blocked.json()["error"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    allowed = client.post("/api/orders/preview", headers=hdrs, json={"high_value_approved": True})
    assert allowed.status_code == 200
    cid = allowed.json()["confirmation_id"]

    order = client.post("/api/orders", headers=hdrs, json={"confirmation_id": cid, "high_value_approved": True})
    assert order.status_code == 201
    oid = order.json()["id"]
    assert order.json()["status"] == "PLACED"

    # Advance PLACED -> ACCEPTED -> PREPARING via simulator
    with SessionLocal() as db:
        o = db.get(Order, oid)
        o.status_updated_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        db.commit()
        assert advance_orders_once(db, interval_seconds=10) >= 1
        o = db.get(Order, oid)
        assert o.status == "ACCEPTED"
        o.status_updated_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        db.commit()
        assert advance_orders_once(db, interval_seconds=10) >= 1
        o = db.get(Order, oid)
        assert o.status == "PREPARING"

    # Cannot cancel once PREPARING
    cancel_fail = client.post(f"/api/orders/{oid}/cancel", headers=hdrs)
    assert cancel_fail.status_code == 400
    assert cancel_fail.json()["error"] == "ORDER_NOT_CANCELLABLE"

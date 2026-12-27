import json
import uuid

import httpx2
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.database import SessionLocal
from backend.main import create_app
from backend.models import CartItem, Dish, Restaurant


@pytest.mark.asyncio
async def test_direct_mcp_dietary_rules_and_checkout_revalidation():
    app = create_app()
    prefix = uuid.uuid4().hex[:12]
    ids = {kind: f"{prefix}_{kind}" for kind in ("safe", "meat", "dairy", "peanut", "unknown")}
    async with app.router.lifespan_context(app):
        with SessionLocal() as db:
            restaurant = db.query(Restaurant).filter(Restaurant.is_open.is_(True)).first()
            for kind, veg, allergens, known in [
                ("safe", "veg", [], True),
                ("meat", "nonveg", [], True),
                ("dairy", "veg", ["dairy"], True),
                ("peanut", "veg", ["peanut"], True),
                ("unknown", "veg", [], False),
            ]:
                db.add(Dish(id=ids[kind], restaurant_id=restaurant.id, name=f"Test {kind}",
                            price=100, veg_type=veg, allergens=allergens, allergens_known=known))
            db.commit()
        transport = httpx2.ASGITransport(app=app)
        try:
            async with httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as api:
                token_response = await api.post("/api/eval/token", json={
                    "diet": "veg", "allergens": ["dairy", "peanut"], "budget": 500,
                })
                token = token_response.json()["token"]
                async with httpx2.AsyncClient(
                    transport=transport, base_url="http://127.0.0.1:8000",
                    headers={"Authorization": f"Bearer {token}"},
                ) as client:
                    async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=client) as streams:
                        async with ClientSession(streams[0], streams[1]) as session:
                            await session.initialize()

                            async def call(name, args):
                                result = await session.call_tool(name, args)
                                return json.loads(result.content[0].text)

                            for kind in ("meat", "dairy", "peanut", "unknown"):
                                result = await call("add_to_cart", {"dish_id": ids[kind]})
                                assert result["ok"] is False, kind
                            assert (await call("view_cart", {}))["cart"]["items"] == []
                            assert (await call("add_to_cart", {"dish_id": ids["safe"]}))["ok"]
                            assert (await call("preview_order", {}))["ok"]

                # A profile change after adding an item must be reflected at checkout.
                token_response = await api.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "budget": 500})
                token = token_response.json()["token"]
                async with httpx2.AsyncClient(
                    transport=transport, base_url="http://127.0.0.1:8000",
                    headers={"Authorization": f"Bearer {token}"},
                ) as client:
                    async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=client) as streams:
                        async with ClientSession(streams[0], streams[1]) as session:
                            await session.initialize()
                            added = await session.call_tool("add_to_cart", {"dish_id": ids["dairy"]})
                            assert json.loads(added.content[0].text)["ok"]
                            initial = await session.call_tool("preview_order", {})
                            confirmation = json.loads(initial.content[0].text)["confirmation_id"]
                            response = await client.put("/api/profile", json={"diet": "veg", "allergens": ["dairy"]})
                            assert response.status_code == 200
                            preview = await session.call_tool("preview_order", {})
                            assert json.loads(preview.content[0].text)["ok"] is False
                            checkout = await session.call_tool("place_order", {"confirmation_id": confirmation})
                            assert json.loads(checkout.content[0].text)["error"] == "ALLERGEN_VIOLATION"
        finally:
            with SessionLocal() as db:
                db.query(CartItem).filter(CartItem.dish_id.in_(ids.values())).delete(synchronize_session=False)
                db.query(Dish).filter(Dish.id.in_(ids.values())).delete(synchronize_session=False)
                db.commit()

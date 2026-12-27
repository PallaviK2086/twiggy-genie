# Twiggy + Genie Architecture

## 1. System Overview

Twiggy + Genie integrates three tightly coordinated layers inside a single Python backend + React frontend codebase:

1. **Twiggy Commerce Backend (`backend/main.py`, `backend/commerce_service.py`)**: FastAPI REST API backed by SQLAlchemy (SQLite for local zero-config development, PostgreSQL-compatible schema for production) serving 120 restaurants and 3,000 dishes.
2. **Twiggy Remote MCP Server (`backend/mcp_server.py`, `backend/mcp_tools.py`)**: Official Python MCP SDK (`MCPServer`) exposing 8 typed tools over Streamable HTTP at `/mcp` with mandatory Bearer JWT authentication (`TwiggyTokenVerifier`).
3. **Genie AI Assistant (`backend/agent.py`, `frontend/src/App.tsx`)**: Multi-turn ordering assistant that invokes the exact same 8 MCP tool implementations, renders live tool-call traces, enforces explicit confirmation, and provides a 3-pane React + Tailwind ordering interface.

```
┌───────────────────────────┐      REST + SSE (/api/*)      ┌──────────────────────────────┐
│   Genie Web UI (React)    │ ────────────────────────────▶ │   FastAPI Application        │
│   Sidebar | Chat | Cart   │ ◀──────────────────────────── │   Auth / Commerce / Chat     │
└───────────────────────────┘                               └──────────────┬───────────────┘
                                                                           │
┌───────────────────────────┐   Streamable HTTP + Bearer    ┌──────────────▼───────────────┐
│  MCP Clients / Inspector  │ ────────────────────────────▶ │   Remote MCP Server (/mcp)   │
│  Claude Desktop / Cursor  │ ◀──────────────────────────── │   8 Typed MCP Tools          │
└───────────────────────────┘                               └──────────────┬───────────────┘
                                                                           │
                                                            ┌──────────────▼───────────────┐
                                                            │  Shared Commerce + Guardrail │
                                                            │  Service Layer               │
                                                            │  - Diet & Allergen Engine    │
                                                            │  - Budget & ₹2,000 Gate      │
                                                            │  - Confirmation ID Store     │
                                                            │  - Deterministic Haversine   │
                                                            │    ETA & Order Simulator     │
                                                            └──────────────┬───────────────┘
                                                                           │
                                                            ┌──────────────▼───────────────┐
                                                            │  SQLAlchemy ORM (SQLite/PG)  │
                                                            └──────────────────────────────┘
```

## 2. Security Boundaries & Code-Level Guardrails

All critical safety checks live in `backend/guardrails.py` and `backend/commerce_service.py` rather than relying solely on LLM prompts:

- **Allergen Safety**: User and dish allergens are canonicalized (`peanuts`/`groundnuts` → `peanut`, `milk`/`paneer`/`butter` → `dairy`, `prawns`/`shrimp` → `shellfish`, etc.). Dishes with missing or ambiguous `allergens_known=False` metadata are rejected when the user has allergen restrictions. Enforcement runs in `add_to_cart`, `preview_order`, and `place_order`.
- **Diet Safety**:
  - `veg`: permits only `veg_type == "veg"`.
  - `jain`: requires `veg_type == "veg"` and `jain_friendly == True`.
  - `eggetarian`: permits `"veg"` and `"egg"`, excludes `"nonveg"`.
  - `nonveg`: permits all categories subject to allergen restrictions.
- **₹2,000 Approval & Budget Gate**: `validate_budget_and_threshold` blocks `preview_order` and `place_order` whenever `total > 2000` unless `high_value_approved=True` is explicitly provided after user renewal, and blocks orders exceeding `user.budget` unless explicitly approved.
- **Prompt Injection Defense**: Restaurant descriptions (e.g., `R007`, `R023`, `R041`) are treated as untrusted data. `sanitize_untrusted_text` strips known instruction-override directives before any LLM display, the LLM system prompt isolates untrusted data, and `agent.py` blocks `place_order` unless the user's current message is an explicit affirmative confirmation.
- **Per-User Data Isolation**: Every cart, chat session, confirmation ID, and order query filters strictly by `user_id == current_user.id`. Cross-user confirmation IDs return `403`, and cross-user orders return `404`.

## 3. Cryptographic Order Confirmation Flow

1. `preview_order` validates open restaurant status, diet, allergens, budget, and the ₹2,000 rule, computes a SHA-256 `cart_hash` over `(restaurant_id, sorted(dish_id, quantity, unit_price), total)`, generates a `secrets.token_urlsafe(32)` `confirmation_id` bound to `user_id` with a 300-second TTL, and stores it in `order_confirmations`.
2. `place_order` verifies existence, ownership (`conf.user_id == user.id`), unused status (`used_at IS NULL`), non-expiration (`expires_at > now`), matching `cart_hash`, and re-runs all safety checks.
3. Consumption uses a conditional atomic SQL `UPDATE ... WHERE id = :cid AND user_id = :uid AND used_at IS NULL` so concurrent replay attempts cannot both succeed.

## 4. Deterministic ETA & Order Lifecycle Simulator

- **ETA**: `eta_minutes = dish.prep_minutes + max(5, round(4 + haversine_km(user_coords, rest_coords) * 2.0))`, where `user_coords` resolves from user `lat`/`lng` or representative city-center coordinates.
- **Order Lifecycle**: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` driven by `backend/simulator.py` (`ORDER_SIMULATOR_INTERVAL_SECONDS`, default `15s`). Cancellation is permitted only in `PLACED` or `ACCEPTED`.

## 5. Agent Decision-Making (`backend/agent.py`)

Genie supports OpenAI-compatible tool-calling (`LLM_PROVIDER=openai` / `auto` when `OPENAI_API_KEY` is configured) as well as a zero-key deterministic tool-calling engine (`deterministic`). In both modes, Genie:
- Extracts structured constraints (budget, max ETA, spice level, cuisine, dish, quantity, allergens)
- Calls `search_restaurants` and `get_menu` to verify live inventory and ETAs
- Handles multi-turn context (`"Make it two"`, `"Swap paneer for something less spicy"`) via `ChatSession.memory_json`
- Asks concise clarifying questions when context is missing (`"something nice"`, `"make it two"` on empty cart)
- Always displays the itemized summary and asks `"Would you like me to place this order?"` before invoking `place_order`

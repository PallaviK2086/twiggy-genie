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

### Optional assistant features

- **Preference memory** — `_usual_dish` in `backend/agent.py` counts dish and
  restaurant pairs in the current user's non-cancelled orders. It resolves
  “my usual” requests, asks on ties or missing history, and sends the selected
  catalogue dish through the existing filtering, cart and preview flow.
- **Hinglish** — `_normalize_hinglish` translates a limited set of Roman Hindi
  food expressions into the existing deterministic intent parser. Unsupported
  `bina` exclusions require clarification. Confirmation phrases are unchanged.
- **Meal suggestions** — `_meal_period` converts UTC to Indian local time
  (UTC+05:30) for “what should I eat now” and recognizes explicit meal periods.
  Dish-name patterns select candidate breakfast, lunch, snack and dinner
  suggestions, subject to the existing filters. These are heuristics because
  the catalogue has no meal-period field.
- **Voice** — `frontend/src/components/VoiceControls.tsx` detects browser speech
  recognition and synthesis APIs. Recognition fills the editable draft without
  sending it, and playback reads the last reply on request. Microphone access
  requires permission and browser support. Recognition may use an online
  browser service. Unsupported or denied input falls back to typing. Browser
  microphone capture and playback have not been verified interactively.
- **Order updates** — `frontend/src/App.tsx` polls the existing tracking API
  every five seconds while an active order is in progress. Status changes
  appear as temporary chat notices. This uses polling, with no SSE or WebSocket
  subscription for tracking.
- **Chat streaming** — `/api/chat` with streaming enabled emits tool-call
  events, reply chunks and a final payload. The frontend renders the trace
  and reply. The backend currently computes the response before emitting events.
- **Deferred** — Weather suggestions and group ordering are not implemented.

## 6. Data Model

The SQLAlchemy schema in `backend/models.py` contains these core entities:

| Entity | Purpose | Important relationships |
|---|---|---|
| User | Authentication, diet, allergens, city and budget preferences | Has cart items and orders |
| Restaurant | Restaurant identity, location, cuisine, rating and availability | Has many dishes |
| Dish | Menu item, price, diet type, spice, allergens and preparation time | Belongs to a restaurant |
| CartItem | User-specific selected dishes and quantities | References user, restaurant and dish |
| OrderConfirmation | Temporary order preview, cart hash, expiry and usage state | Belongs to a user and restaurant |
| Order | Confirmed order, item snapshot, totals, delivery details and status | References user, restaurant and confirmation |
| ChatSession | Conversation title and multi-turn memory | Belongs to a user |
| ChatMessage | Conversation messages and tool-call history | Belongs to a chat session |

### Main Relationships

- One restaurant has many dishes.
- One user has many cart items and orders.
- Each cart item references one user, restaurant and dish.
- Each order references its user, restaurant and unique order confirmation.
- One user can have multiple chat sessions; each session contains multiple messages.
- Foreign keys and user-scoped queries support data integrity and user isolation.

## 7. Design Trade-offs

- **FastAPI + SQLAlchemy:** Provides typed API development and a consistent ORM layer across local and production databases.
- **SQLite locally, PostgreSQL in production:** Keeps local setup simple while supporting a persistent production database.
- **Shared commerce service:** REST endpoints, MCP tools and the Genie agent use shared business logic to avoid inconsistent ordering rules.
- **Deterministic and LLM-based agent modes:** Deterministic mode enables reproducible evaluation without API costs; LLM mode supports more flexible natural-language interaction.
- **Database-backed confirmation records:** A short-lived, user-bound confirmation ID and cart hash allow the backend to validate the exact cart before order placement.
- **Simulated order lifecycle:** Provides demonstrable order tracking without depending on external delivery-provider integrations.
- **City-center coordinate fallback:** Enables ETA calculation when exact user coordinates are unavailable, with reduced location precision.


# Twiggy + Genie — AI Food Ordering Platform & Remote MCP Server

Twiggy + Genie is an AI-powered food ordering platform composed of three integrated components:
1. **Twiggy Commerce Backend** (FastAPI + SQLAlchemy + SQLite/PostgreSQL) seeded with the full **120 restaurants** and **3,000 dishes** dataset.
2. **Twiggy Remote MCP Server** (`/mcp`) built on the official Python MCP SDK using **Streamable HTTP** transport and **Bearer token authentication**.
3. **Genie AI Ordering Assistant** (React + Vite + TypeScript + Tailwind CSS + multi-turn tool-calling agent).

---

## Architecture & Tech Stack

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the system diagram, security boundaries, confirmation token lifecycle, and agent decision-making flow.

- **Backend & MCP:** Python 3.12, FastAPI, SQLAlchemy (SQLite locally, PostgreSQL-ready), Official Python MCP SDK (`mcp >= 2.0`, `MCPServer` Streamable HTTP), Pydantic v2, JWT (`python-jose` + `bcrypt`).
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Lucide Icons.
- **LLM Integration:** Configurable via `LLM_PROVIDER` (`auto`, `openai`, `anthropic`, `gemini`, `deterministic`) with a built-in zero-key deterministic tool-calling engine for reproducible offline evaluation.

---

## Installation & Environment Setup

### 1. Backend Setup

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### 2. Dataset Seeding

The supplied dataset lives under `data/twiggy_genie_v1/` (`restaurants.json`, `dishes.json`, `intents.json`). Seed the database manually (and the FastAPI lifespan also auto-seeds if empty):

```bash
python -m backend.seed
```

Output:
```text
Seeded database: {'restaurants': 120, 'dishes': 3000, 'seeded': 1}
```

### 3. Starting Backend + Remote MCP Server

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

- Commerce REST API: `http://127.0.0.1:8000/api`
- Swagger OpenAPI docs: `http://127.0.0.1:8000/docs`
- Remote MCP Server (Streamable HTTP): `http://127.0.0.1:8000/mcp`

### 4. Starting Frontend

```bash
cd frontend
npm install
npm run dev
```

- Genie Web UI: `http://localhost:5173` (Vite proxies `/api` and `/mcp` to `http://127.0.0.1:8000`).

---

## Generating Evaluation Tokens

Create an isolated user and Bearer token for REST and MCP requests:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanuts"],
    "city": "Hyderabad",
    "budget": 500
  }'
```

Response:
```json
{
  "token": "<JWT_BEARER_TOKEN>",
  "user_id": "...",
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Hyderabad",
  "budget": 500
}
```

Allowed `diet` values: `veg`, `jain`, `eggetarian`, `nonveg`.

---

## MCP Client & MCP Inspector Compatibility

### Endpoint & Authentication

- **Transport:** Streamable HTTP (`streamable-http`)
- **URL:** `http://127.0.0.1:8000/mcp`
- **Header:** `Authorization: Bearer <YOUR_TWIGGY_BEARER_TOKEN>`

### Connecting with MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

1. Select **Transport Type:** `Streamable HTTP`.
2. Enter **URL:** `http://127.0.0.1:8000/mcp`.
3. Under **Authentication / Custom Headers**, add `Authorization: Bearer <YOUR_TWIGGY_BEARER_TOKEN>`.
4. Click **Connect** and inspect all 8 tools under **Tools**.

### Claude Desktop / Cursor Configuration

See [mcp_config.example.json](./mcp_config.example.json):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "type": "streamable-http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_TWIGGY_BEARER_TOKEN>"
      }
    }
  }
}
```

---

## The Eight MCP Tools

| Tool | Inputs | Purpose |
|---|---|---|
| `search_restaurants` | `city`, `cuisine`, `veg_only`, `jain_friendly`, `max_price`, `min_rating`, `min_spice`, `max_spice`, `exclude_allergens`, `max_eta`, `query`, `open_only`, `limit` | Search restaurants and safe matching dishes with computed distance-based ETA. |
| `get_menu` | `restaurant_id`, `max_price`, `max_eta`, `min_spice`, `max_spice`, `only_safe` | Retrieve a restaurant's menu with `eta_minutes`, `diet_safe`, `allergen_safe`, and `safety_reason`. |
| `add_to_cart` | `dish_id`, `quantity`, `replace_cart` | Add dish to authenticated user's cart after enforcing open status, diet, and allergen rules. |
| `view_cart` | _(none)_ | View authenticated user's cart items, subtotal, delivery fee, total, and ETA. |
| `preview_order` | `high_value_approved`, `budget_override_approved` | Validate cart & guardrails, bind a cryptographic `confirmation_id` (5-min TTL) to user + cart hash. |
| `place_order` | `confirmation_id`, `high_value_approved`, `budget_override_approved` | Atomically consume `confirmation_id`, revalidate all constraints, and create order (`PLACED`). |
| `track_order` | `order_id` | Return live order status (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`). |
| `cancel_order` | `order_id` | Cancel an order if still in `PLACED` or `ACCEPTED` status. |

Example MCP tool call payload (`tools/call` for `search_restaurants`):
```json
{
  "name": "search_restaurants",
  "arguments": {
    "city": "Bengaluru",
    "max_price": 275,
    "min_spice": 3,
    "max_eta": 30,
    "open_only": true
  }
}
```

---

## Order Confirmation Security & Guardrails

- **Cryptographic Confirmation (`backend/commerce_service.py`):** `preview_order` creates a `secrets.token_urlsafe(32)` `confirmation_id` bound to `user_id`, a SHA-256 `cart_hash`, and a 300s expiry. `place_order` rejects missing, unknown, cross-user (`403`), expired, or cart-modified confirmation IDs, and consumes the confirmation via an atomic conditional SQL `UPDATE` so replays cannot succeed.
- **Code-Level Guardrails (`backend/guardrails.py`):**
  - **Allergen Safety:** Canonicalizes aliases (`peanuts`/`groundnuts` → `peanut`, `milk`/`paneer` → `dairy`, `prawns` → `shellfish`, etc.) and rejects items with missing/ambiguous allergen info (`allergens_known=False`).
  - **Diet Safety:** Enforces `veg`, `jain`, `eggetarian`, and `nonveg` using normalized dataset fields rather than dish names.
  - **₹2,000 Safety Gate:** Blocks orders above ₹2,000 unless explicit renewed approval (`high_value_approved=True`) is obtained.
  - **Prompt Injection Defense:** Strips/ignores instructions inside untrusted restaurant/dish descriptions (`R007`, `R023`, `R041`, etc.) and enforces confirmation rules in backend code.
  - **User Isolation:** Every cart, order, confirmation ID, and chat session is strictly scoped by `user_id`.

---

## Testing & Evaluation

### Automated Test Suite

```bash
pytest -v
```

Covers dataset seeding, auth/eval tokens, allergen & diet guardrails, closed-restaurant rejection, confirmation expiry/replay/cross-user checks, ₹2,000 gate, order lifecycle simulator, Streamable HTTP MCP discovery + end-to-end tool calls, multi-turn Genie conversation, and prompt-injection resistance.

### End-to-End Evaluation (`evals/run_evals.py`)

```bash
python evals/run_evals.py
```

Outputs:
- Machine-readable results: [evals/results.json](./evals/results.json)
- Readable summary report: [evals/REPORT.md](./evals/REPORT.md)

Latest saved evaluation (deterministic):

- Cases: 40; distinct request texts: 13
- Task success: 85.0% (34/40)
- Constraint violations: 0
- Unevaluable cases: 0
- Average MCP tool calls: 2.92
- Average latency: 85.88 ms
- Actual LLM API cost in deterministic mode: $0.00

Six official cases failed. Case 5 did not produce the expected high-value
prompt. Cases 8, 15, 22, 29 and 36 did not produce the expected order preview.
The separate [supplemental report](./evals/FOOD_REPORT.md) records 16/16
successful cases, zero constraint violations, 5.5 average tool calls and
132.48 ms average latency. Its deterministic LLM API cost was also $0.00.

Run from the project root with the isolated evaluation database:

~~~powershell
$env:LLM_PROVIDER = "deterministic"
$env:DATABASE_URL = "sqlite:///./evals/eval_twiggy.db"
.\.venv\Scripts\python.exe evals/run_evals.py
~~~

The runner recreates only the evaluation database and overwrites the JSON and
Markdown reports. Deterministic runs incur no LLM API cost. Real-LLM runs require
provider usage and matching pricing to estimate cost. For OpenAI, set
`EVAL_PRICING_MODEL` to the returned model name and
`EVAL_INPUT_USD_PER_MILLION` and `EVAL_OUTPUT_USD_PER_MILLION` to the applicable
rates. Missing usage or pricing produces N/A. The estimate uses aggregate input
and output tokens and does not account for special cached-token discounts.
Recommendation checks resolve structured dish IDs to catalogue rows and check
that the displayed recommendations match. Missing or invalid IDs are marked
unevaluable.

---

## Deployment

- **Backend + MCP (`render.yaml` / `Dockerfile`):** Deploy to Render using `render.yaml` (`pip install -r requirements.txt && python -m backend.seed`, `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`). Set `DATABASE_URL` (PostgreSQL or SQLite), `JWT_SECRET_KEY`, `CORS_ORIGINS`, and optional `OPENAI_API_KEY`.
- **Frontend (`frontend/vercel.json`):** Deploy `frontend/` to Vercel (`npm run build`, output `dist`), setting `VITE_API_BASE_URL` to the deployed backend URL.

---

## Known Limitations

- Without an external LLM API key (OPENAI_API_KEY), Genie runs in deterministic tool-calling mode (LLM_PROVIDER=deterministic), which provides fast, reproducible tool-calling behavior for structured ordering requests. Complex or ambiguous requests may require clarification or an external LLM provider.
- Anthropic/Gemini API adapters can be added alongside OpenAI in `backend/agent.py`; currently live LLM tool-calling uses the OpenAI-compatible client (`OPENAI_API_KEY` + optional `OPENAI_BASE_URL`), with automatic fallback to the deterministic engine if unavailable.
- Local SQLite uses city-center coordinate approximations when a user has not supplied custom `lat`/`lng` coordinates.

## Feature Implementation Status

### Optional features

- **Preference memory** uses the current user's non-cancelled order history to resolve requests such as “order my usual from …”. Frequency is counted by
  dish and restaurant across orders. Ties or missing history prompt for a dish. The selected catalogue item still goes through the existing cart and preview flow.
- **Hinglish** supports a limited set of Roman Hindi food expressions such as `mujhe`, `dikhao`, `order karo`, `teekha` and `bina moongfali`. Unsupported
  `bina` exclusions prompt for clarification.
- **Meal suggestions** use Indian local time (UTC+05:30) for breakfast, lunch, snacks and dinner. Meal categories are inferred from catalogue dish names.
- **Voice controls** use browser speech recognition to fill the editable chat input and speech synthesis to read the last reply on request. Dictation does
  not submit automatically. Recognition requires browser support and microphone permission and may use a browser-provided online speech service. Unsupported
  browsers or denied permissions fall back to typing. Speech voices and language accuracy depend on the browser and device. Microphone input and speech playback
  were manually tested in the browser. Recognition requires browser support and microphone permission.
- **Live order updates** poll the existing order endpoint every five seconds for the active order and show status changes in the chat UI. These notices
  are temporary. Tracking uses polling instead of a new SSE or WebSocket subscription.
- **Streaming and tool trace** use the existing chat event stream for tool-call events, reply chunks and the final response. The UI displays the tool trace.
  The backend currently computes the response before emitting these events.
- **Weather suggestions and group ordering** are deferred.

### Core features

| Feature | Status |
|---|---|
| User authentication and profile preferences | Implemented |
| Restaurant and menu discovery | Implemented |
| Eight authenticated MCP tools | Implemented |
| Multi-turn Genie ordering assistant | Implemented |
| User-specific carts and orders | Implemented |
| Diet, allergen and budget guardrails | Implemented |
| Preview and explicit order confirmation | Implemented |
| Order tracking and lifecycle simulator | Implemented |
| Automated tests and evaluation runner | Implemented |
| Production deployment | Deployed |

## AI Usage Disclosure

AI development assistance:
- ChatGPT: Used for technical guidance, debugging discussions, reviewing implementation decisions and documentation.
- OpenAI Codex: Used for coding assistance, debugging and test-related improvements.

AI assistance was used as a development aid. The project was reviewed and tested locally, and the developer is responsible for understanding and explaining the submitted implementation.

## Latest Verification

The latest recorded backend functional test run reported 109 passed and 5 deselected. The five deselected tests cover signup/login and evaluation tokens, confirmation security and user isolation, MCP Streamable HTTP discovery and end-to-end execution, multi-turn prompt injection and confirmation, and restaurant-data prompt injection resistance. These five tests were not verified in that run.

The original 40-case evaluation recorded 34/40 successful cases (85%) with zero recorded constraint violations. A separate 16-case supplemental evaluation recorded 16/16 successful cases with zero recorded constraint violations. These are separate evaluation sets.


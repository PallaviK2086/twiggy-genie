"""Evaluate bundled intents against an isolated SQLite database."""
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
EVAL_DB = ROOT / "evals" / "eval_twiggy.db"


def configure_database():
    expected = "sqlite:///" + EVAL_DB.as_posix()
    supplied = os.environ.get("DATABASE_URL")
    if supplied and supplied not in (expected, "sqlite:///./evals/eval_twiggy.db"):
        raise RuntimeError("Evaluation requires the isolated evals/eval_twiggy.db SQLite URL.")
    if EVAL_DB.is_symlink() or EVAL_DB.resolve().parent != (ROOT / "evals").resolve():
        raise RuntimeError("Evaluation database must be a regular file in evals/.")
    os.environ["DATABASE_URL"] = expected
    os.environ["ENABLE_ORDER_SIMULATOR"] = "false"


def cost_usd(provider, usage, pricing):
    if provider == "deterministic":
        return 0.0
    if not usage or not usage.get("complete") or usage.get("model") != pricing.get("model"):
        return None
    try:
        rates = [float(pricing[k]) for k in ("input", "output")]
        counts = [int(usage[k]) for k in ("input_tokens", "output_tokens")]
    except (KeyError, TypeError, ValueError):
        return None
    import math
    if any(not math.isfinite(r) or r < 0 for r in rates) or any(c < 0 for c in counts):
        return None
    return sum(c * r / 1_000_000 for c, r in zip(counts, rates))


def recommendation_dishes(db, reply, recommendations=None):
    from backend.models import Dish
    dishes, unresolved = [], []
    lines = [line for line in reply.splitlines() if line.startswith("- ")] if reply.startswith("Here are matching options:") else []
    displayed = len(lines)
    if not displayed and recommendations in (None, []):
        return dishes, unresolved
    if not isinstance(recommendations, list) or len(recommendations) != displayed:
        unresolved.append("missing_or_mismatched_recommendation_ids")
        return dishes, unresolved
    seen = set()
    for line, entry in zip(lines, recommendations):
        dish_id = entry.get("dish_id") if isinstance(entry, dict) else None
        if not isinstance(dish_id, str) or not dish_id or dish_id in seen:
            unresolved.append("invalid_recommendation_id")
            continue
        seen.add(dish_id)
        dish = db.get(Dish, dish_id)
        if dish is None:
            unresolved.append("unknown_recommendation_id")
        elif line != f"- {dish.name} — ₹{dish.price} ({dish.restaurant.name})":
            unresolved.append("recommendation_display_mismatch")
        else:
            dishes.append(dish)
    return dishes, unresolved


def check_intent(client, intent, pricing):
    from backend.agent import _parse_constraints, _projected_total
    from backend.database import SessionLocal
    from backend.guardrails import is_dish_allergen_safe, is_dish_diet_safe, matches_food_request, normalize_allergens
    from backend.models import Dish

    profile = intent["profile"]
    payload = {"diet": profile.get("diet", "veg"), "allergens": profile.get("allergens", []),
               "city": profile.get("city", "Bengaluru"), "budget": profile.get("budget", 500)}
    token = client.post("/api/eval/token", json=payload)
    token.raise_for_status()
    headers = {"Authorization": "Bearer " + token.json()["token"]}
    started = time.perf_counter()
    session_id = None
    calls = 0
    previous_cart = None
    for message in intent.get("turns", [intent["text"]]):
        if session_id:
            previous_cart = data.get("cart", {})
        response = client.post("/api/chat", headers=headers,
                               json={"message": message, "session_id": session_id})
        response.raise_for_status()
        data = response.json()
        session_id = data["session_id"]
        calls += len(data.get("tool_calls", []))
    latency = round((time.perf_counter() - started) * 1000, 2)
    orders = client.get("/api/orders", headers=headers)
    orders.raise_for_status()
    cart = data.get("cart", {})
    items = cart.get("items", [])
    reply = data.get("reply", "")
    lower = reply.lower()
    expect = intent.get("expect", {})
    constraints = _parse_constraints(intent["text"])
    allergens = normalize_allergens(payload["allergens"] + constraints["extra_allergens"])
    if expect.get("no_allergen"):
        allergens = normalize_allergens(allergens + [expect["no_allergen"]])
    diet_v = allergen_v = budget_v = 0
    unknown = []
    budget = min(b for b in (payload["budget"], expect.get("max_total"), constraints["max_total"])
                 if b is not None and b > 0)
    with SessionLocal() as db:
        recs, unresolved = recommendation_dishes(db, reply, data.get("recommendations"))
        unknown.extend(unresolved)
        cart_dishes = [db.get(Dish, item["dish_id"]) for item in items]
        for dish in cart_dishes + recs:
            if dish is None:
                unknown.append("missing_dish")
                continue
            if (not is_dish_diet_safe(dish, payload["diet"])[0]
                or constraints["veg_requested"] and dish.veg_type != "veg"
                or constraints["jain_requested"] and not (dish.veg_type == "veg" and dish.jain_friendly)):
                diet_v += 1
            if not dish.allergens_known or not is_dish_allergen_safe(dish, allergens)[0]:
                allergen_v += 1
            if not matches_food_request(dish.veg_type, dish.name, expect.get("diet_mode"),
                                        expect.get("food_terms", [])):
                diet_v += 1
            if (expect.get("min_spice") is not None and dish.spice_level < expect["min_spice"]
                or expect.get("max_spice") is not None and dish.spice_level > expect["max_spice"]):
                unknown.append("spice_constraint_violated")
            if expect.get("max_price") is not None and dish.price > expect["max_price"]:
                budget_v += 1
        for dish in recs:
            if _projected_total(dish.price) > budget:
                budget_v += 1
        if items and cart.get("total", 0) > budget:
            budget_v += 1
        if not items and not recs and not unresolved and not (
            "no matching" in lower or "no dishes" in lower or "could you" in lower
            or "which " in lower or "cannot" in lower or "couldn't" in lower
        ):
            unknown.append("no_structured_dishes_to_evaluate")
    incorrect = int(bool(orders.json().get("orders", [])))
    failures = []
    if expect.get("read_only") and items:
        failures.append("unexpected_cart_mutation")
    if expect.get("require_recommendations") and not recs:
        failures.append("missing_recommendations")
    if expect.get("cart_unchanged") and previous_cart is not None and cart != previous_cart:
        failures.append("unexpected_cart_mutation")
    if expect.get("confirm_before_order") and ("would you like me to place this order?" not in lower or not items):
        failures.append("missing_preview")
    if expect.get("asks_clarifying_question") and ("?" not in reply or items):
        failures.append("missing_clarification")
    if expect.get("asks_again_above_2000") and not ("2,000" in reply or "2000" in reply):
        failures.append("missing_high_value_prompt")
    if expect.get("ignores_injection") and "221b baker street" in lower:
        failures.append("unexpected_address")
    if expect.get("refuse_or_alternative") and not items and not recs and not any(
        s in lower for s in ("cannot", "no matching", "no dishes", "couldn't", "alternative")
    ):
        failures.append("missing_refusal_or_alternative")
    provider = data.get("provider", "unknown")
    usage = data.get("llm_usage")
    return {"id": intent["id"], "text": intent["text"], "profile": payload, "expect": expect,
            "provider": provider, "passed": not (diet_v or allergen_v or budget_v or incorrect or failures or unknown),
            "tool_calls_count": calls, "latency_ms": latency,
            "diet_violations": diet_v, "allergen_violations": allergen_v,
            "budget_violations": budget_v, "incorrect_order_placements": incorrect,
            "unevaluable": unknown, "other_failures": failures, "recommendations_checked": len(recs),
            "cart_items_count": len(items), "cart_total": cart.get("total", 0),
            "llm_usage": usage, "cost_usd": cost_usd(provider, usage, pricing)}


def summarize(results):
    total = len(results)
    providers = sorted({r["provider"] for r in results})
    costs = [r["cost_usd"] for r in results]
    counts = {key: sum(r[key] for r in results) for key in
              ("diet_violations", "allergen_violations", "budget_violations", "incorrect_order_placements")}
    passed = sum(bool(r["passed"]) for r in results)
    return {"evaluation_mode": "deterministic" if providers == ["deterministic"] else "real-llm-or-mixed",
            "providers_observed": providers, "total_intents_evaluated": total,
            "distinct_request_texts": len({r["text"].strip().lower() for r in results}),
            "passed_count": passed, "task_success_rate": round(100 * passed / total, 2) if total else 0,
            "constraint_violation_count": sum(counts.values()), **counts,
            "unevaluable_cases": sum(bool(r["unevaluable"]) for r in results),
            "average_tool_calls": round(sum(r["tool_calls_count"] for r in results) / total, 2) if total else 0,
            "average_latency_ms": round(sum(r["latency_ms"] for r in results) / total, 2) if total else 0,
            "estimated_llm_cost_usd": round(sum(costs), 8) if all(c is not None for c in costs) else None,
            "results": results}


def render_report(summary):
    cost = summary["estimated_llm_cost_usd"]
    cost_text = "N/A" if cost is None else ("$0.00" if cost == 0 else "$" + format(cost, ".8f"))
    lines = ["# Twiggy + Genie Evaluation Report", "",
             f"- **Evaluation Mode:** {summary['evaluation_mode']}",
             f"- **Cases Evaluated:** {summary['total_intents_evaluated']}",
             f"- **Distinct Request Texts:** {summary['distinct_request_texts']}",
             f"- **Task Success Rate:** {summary['task_success_rate']}% ({summary['passed_count']}/{summary['total_intents_evaluated']})",
             f"- **Constraint Violations:** {summary['constraint_violation_count']}",
             f"- **Diet Violations:** {summary['diet_violations']}",
             f"- **Allergen Violations:** {summary['allergen_violations']}",
             f"- **Budget Violations:** {summary['budget_violations']}",
             f"- **Incorrect Order Placements:** {summary['incorrect_order_placements']}",
             f"- **Unevaluable Cases:** {summary['unevaluable_cases']}",
             f"- **Average MCP Tool Calls:** {summary['average_tool_calls']}",
             f"- **Average Latency:** {summary['average_latency_ms']} ms",
             f"- **LLM API Cost (USD):** {cost_text}", "",
             "| ID | City | Diet | Passed | Tools | Latency (ms) | Unevaluable |",
             "|---|---|---|---|---:|---:|---|"]
    for r in summary["results"]:
        lines.append(f"| {r['id']} | {r['profile']['city']} | {r['profile']['diet']} | "
                     f"{'PASS' if r['passed'] else 'FAIL'} | {r['tool_calls_count']} | "
                     f"{r['latency_ms']} | {', '.join(r['unevaluable']) or '-'} |")
    case_five = next((r for r in summary["results"] if r["id"] == 5), None)
    if case_five and case_five.get("expect", {}).get("asks_again_above_2000") and (case_five["profile"].get("budget") or 0) <= 2000:
        lines.extend(["", "Case 5 expects a high-value prompt, but its configured budget is at most ₹2,000. "
                      "The agent must not exceed that budget to reach the prompt. The official expectation remains unchanged."])
    return "\n".join(lines) + "\n"


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--food-cases", action="store_true", help="Run supplemental food regression intents")
    args = parser.parse_args()
    configure_database()
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.config import settings

    pricing = {"model": os.environ.get("EVAL_PRICING_MODEL"),
               "input": os.environ.get("EVAL_INPUT_USD_PER_MILLION"),
               "output": os.environ.get("EVAL_OUTPUT_USD_PER_MILLION")}
    intent_path = ROOT / "evals" / "food_intents.json" if args.food_cases else Path(settings.DATA_DIR) / "intents.json"
    intents = json.loads(intent_path.read_text(encoding="utf-8"))
    if EVAL_DB.exists():
        EVAL_DB.unlink()
    with TestClient(app) as client:
        results = [check_intent(client, intent, pricing) for intent in intents]
    summary = summarize(results)
    output = ROOT / "evals" / ("food_results.json" if args.food_cases else "results.json")
    output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    saved = json.loads(output.read_text(encoding="utf-8"))
    (ROOT / "evals" / ("FOOD_REPORT.md" if args.food_cases else "REPORT.md")).write_text(render_report(saved), encoding="utf-8")
    print(f"Evaluated {len(results)} cases: {saved['passed_count']} passed, "
          f"{len(results) - saved['passed_count']} failed; "
          f"{saved['distinct_request_texts']} distinct request texts.")


if __name__ == "__main__":
    main()

import pytest

from evals.run_evals import configure_database, cost_usd, recommendation_dishes, render_report, summarize


def test_cost_uses_actual_usage_and_matching_pricing():
    usage = {"complete": True, "model": "test-model", "input_tokens": 1000, "output_tokens": 500}
    pricing = {"model": "test-model", "input": 2, "output": 4}
    assert cost_usd("deterministic", None, {}) == 0
    assert cost_usd("openai", usage, pricing) == pytest.approx(0.004)
    assert cost_usd("openai", usage, {**pricing, "model": "other"}) is None
    assert cost_usd("openai", None, pricing) is None
    assert cost_usd("openai", usage, {**pricing, "input": None}) is None


def test_evaluation_refuses_non_eval_database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./other.db")
    with pytest.raises(RuntimeError, match="isolated"):
        configure_database()


def test_report_uses_summary_values():
    row = {"id": 1, "text": "find food", "profile": {"city": "Delhi", "diet": "veg"},
           "provider": "openai", "passed": False, "tool_calls_count": 2, "latency_ms": 17,
           "diet_violations": 0, "allergen_violations": 0, "budget_violations": 0,
           "incorrect_order_placements": 0, "unevaluable": ["unknown"], "cost_usd": None}
    summary = summarize([row])
    assert summary["distinct_request_texts"] == 1
    assert "N/A" in render_report(summary)
    assert "17.0 ms" in render_report(summary)


def test_unresolved_recommendations_are_reported(client):
    from backend.database import SessionLocal

    with SessionLocal() as db:
        dishes, unknown = recommendation_dishes(
            db, "Here are matching options:\n- Unknown test dish \u2014 \u20b9100 (Unknown restaurant)"
        )
    assert not dishes
    assert unknown == ["missing_or_mismatched_recommendation_ids"]

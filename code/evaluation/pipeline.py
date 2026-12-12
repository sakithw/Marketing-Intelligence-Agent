"""End-to-end deterministic + AI enrichment gate for one case."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from agent.backend_adapter import BackendServices, adapt_backend_bundle
from agent.orchestrator import enrich_plan, set_allocation_validator
from agent.trace import TraceRecorder
from backend.analysis import calculate_comparison_metrics, comparison_validity, delivered_video_windows, estimate_experiment_feasibility
from backend.eligibility import evaluate_creative_eligibility
from backend.metrics import candidate_metrics
from evaluation.numerical import normalize_plan, validate_plan
from evaluation.reporting import evaluate_case


def build_backend_services() -> BackendServices:
    """Bind intelligence tools to the deterministic campaign services."""
    return BackendServices(
        candidate_metrics=candidate_metrics,
        comparison_metrics=calculate_comparison_metrics,
        comparison_validity=comparison_validity,
        video_windows=delivered_video_windows,
        creative_eligibility=evaluate_creative_eligibility,
        experiment_feasibility=estimate_experiment_feasibility,
        plan_validator=validate_plan,
    )


def run_agent_case(bundle: dict[str, Any], model_client: Any, *, services: BackendServices | None = None) -> dict[str, Any]:
    """Run the numerical baseline, AI enrichment and independent evaluators.

    A missing client or a failed/fallback model call is an explicit failure;
    an offline baseline is never labelled as an AI-generated result.
    """
    case_id = str(bundle.get("case_id", "unknown"))
    services = services or build_backend_services()
    trace = TraceRecorder(case_id)
    trace.record("pipeline_started", mode="ai_agent")
    baseline = __import__("optimization.optimizer", fromlist=["plan_budget"]).plan_budget(bundle)
    before = _call_count(model_client)
    baseline_verdict = validate_plan(bundle, baseline)
    if baseline_verdict["verdict"] != "pass":
        trace.record("baseline_rejected", verdict=baseline_verdict["verdict"], errors=baseline_verdict.get("errors", []))
        return {"case_id": case_id, "status": "baseline_invalid", "plan": baseline, "numerical": baseline_verdict, "reasoning": None, "model_calls": 0}
    if model_client is None:
        trace.record("ai_unavailable", reason="no_model_client")
        return {"case_id": case_id, "status": "ai_unavailable", "plan": None, "numerical": baseline_verdict, "reasoning": None, "model_calls": 0, "error": "No model client configured; use an explicitly labelled offline baseline workflow."}

    bundle = adapt_backend_bundle(deepcopy(bundle), services)
    bundle.setdefault("data_quality", {}).setdefault("warnings", [])
    bundle["data_quality"]["experiment_feasibility"] = estimate_experiment_feasibility(bundle, baseline)
    set_allocation_validator(normalize_plan)
    plan = enrich_plan(bundle, baseline, model_client, services=services)
    calls = _call_count(model_client) - before
    if calls < 1:
        trace.record("ai_execution_failed", model_calls=calls)
        return {"case_id": case_id, "status": "ai_execution_failed", "plan": None, "numerical": baseline_verdict, "reasoning": None, "model_calls": calls, "error": "AI subsystem returned its fallback plan without a successful model response."}
    evaluation = evaluate_case(bundle, plan, model_client)
    numerical = evaluation["numerical"]
    trace.record("numerical_validation", verdict=numerical["verdict"], errors=numerical.get("errors", []), warnings=numerical.get("warnings", []))
    reasoning = evaluation["reasoning"]
    semantic_review_ok = isinstance(reasoning.get("model_review"), dict) and isinstance(reasoning["model_review"].get("checks"), list)
    trace.record("reasoning_evaluation", verdict=reasoning.get("verdict"), model_review_available=semantic_review_ok)
    if evaluation["verdict"] == "fail" or numerical["verdict"] != "pass" or reasoning["verdict"] != "pass" or not semantic_review_ok:
        status = "validation_failed"
        final_plan = None
    else:
        status = "complete"
        final_plan = plan
    usage = model_client.usage_report() if hasattr(model_client, "usage_report") else None
    trace.record("pipeline_complete" if status == "complete" else "pipeline_rejected", status=status, model_calls=_call_count(model_client) - before, usage=usage)
    return {"case_id": case_id, "status": status, "plan": final_plan, "baseline": baseline, "baseline_validation": baseline_verdict, "evaluation": evaluation, "numerical": numerical, "reasoning": reasoning, "model_calls": _call_count(model_client) - before, "usage": usage}


def _call_count(client):
    if client is None:
        return 0
    if hasattr(client, "calls"):
        return len(client.calls)
    if hasattr(client, "usage"):
        return len(client.usage)
    return 0

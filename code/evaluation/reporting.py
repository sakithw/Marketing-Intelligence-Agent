"""Combine numerical and semantic evaluator findings for one case."""

from __future__ import annotations

import json
from typing import Any
from pathlib import Path

from backend.eligibility import evaluate_creative_eligibility
from evaluation.numerical import validate_plan
from evaluation.reasoning import evaluate_reasoning


def evaluate_case(bundle: dict[str, Any], plan: dict[str, Any], model_client: Any = None) -> dict[str, Any]:
    numeric = validate_plan(bundle, plan)
    reasoning = evaluate_reasoning(bundle, plan, model_client)
    allocs = plan.get("allocations_json", []) if isinstance(plan, dict) else []
    creative = [evaluate_creative_eligibility(bundle, str(row.get("ad_variant_id")), str(row.get("scope", {}).get("scope_id"))) for row in allocs if isinstance(row, dict) and isinstance(row.get("scope"), dict)]
    eligibility_ok = all(row.get("eligible") is True for row in creative)
    numerical_errors = numeric.get("errors", [])
    reasoning_checks = reasoning.get("checks", [])
    checks = [
        _check("evidence_retrieval", "fail" if any(w.get("severity") == "error" for w in bundle.get("data_quality", {}).get("warnings", [])) else "pass", "Bundle retrieval warnings are reviewed; evidence references must be grounded."),
        _check("historical_cutoff", _named(numeric, "future") and _named(numeric, "evidence_ids_exist") or not any("future" in e.lower() for e in numerical_errors), "Cited evidence must be visible by as_of."),
        _check("metric_correctness", not any("metric" in e.lower() for e in numerical_errors), "Primary and secondary metrics are independently recomputed."),
        _check("allocation_and_budget", _named(numeric, "budget_reconciliation") and _named(numeric, "unique_pairs"), "Budget conservation and unique placements are checked."),
        _check("eligibility_and_capacity", "fail" if any(row.get("eligible") is False for row in creative) or any(("eligible" in e.lower() or "capacity" in e.lower() or "limit" in e.lower()) for e in numerical_errors) else "pass" if eligibility_ok else "needs_review", "Client campaign, eligible scope, spend and capacity constraints are checked.", details=creative),
        _check("secondary_constraint", not any("secondary" in e.lower() for e in numerical_errors), "Secondary metric compliance is independently checked."),
        _check("creative_evidence_quality", _reasoning_ok(reasoning_checks, "creative_ad_ids_grounded"), "Creative recommendations must cite known creatives; semantic review is required for claims."),
        _check("comparison_and_causal_validity", _reasoning_ok(reasoning_checks, "comparison_reference_grounded"), "Completed comparisons must exist and causal claims require audit support."),
        _check("experiment_feasibility", _has_feasibility(bundle), "Experiment cost and timing use only explicit inputs; unknowns remain unknown."),
        _check("rationale_consistency", _reasoning_ok(reasoning_checks, "objective_alignment"), "Rationale and decision metrics are checked against the request objective."),
        _check("output_schema", _reasoning_ok(reasoning_checks, "required_output_fields") and all(_named(numeric, key + "_shape") for key in ("allocations_json", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json")), "Output fields and JSON array shapes follow the local published contract."),
    ]
    model_review_ok = isinstance(reasoning.get("model_review"), dict) and isinstance(reasoning["model_review"].get("checks"), list)
    final = "fail" if numeric.get("verdict") == "fail" or any(x["status"] == "fail" for x in checks) else "needs_review" if any(x["status"] == "needs_review" for x in checks) or not model_review_ok or reasoning.get("verdict") != "pass" else "pass"
    return {"case_id": str(bundle.get("case_id")), "verdict": final, "checks": checks, "numerical": numeric, "reasoning": reasoning, "model_review_available": model_review_ok}


def write_development_reports(directory: str | Path, results: list[dict[str, Any]], *, usage: dict[str, Any] | None = None, run_kind: str = "development") -> tuple[Path, Path]:
    """Write clearly labelled non-submission evaluation and usage reports."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    evaluation_path, usage_path = root / "evaluation.md", root / "usage_report.md"
    lines = [f"# Evaluation report ({run_kind})", "", "Development report. This is not the official full scored-run evaluation.", "", "| case_id | verdict | model review | checks requiring review/failure |", "|---|---|---:|---|"]
    for result in results:
        evaluation = result.get("evaluation", {})
        checks = evaluation.get("checks", []) if isinstance(evaluation, dict) else []
        nonpass = [f"{item.get('name')}={item.get('status')}" for item in checks if item.get("status") != "pass"]
        lines.append(f"| {result.get('case_id', evaluation.get('case_id', 'unknown'))} | {evaluation.get('verdict', result.get('status', 'unavailable'))} | {evaluation.get('model_review_available', False)} | {', '.join(nonpass) or 'none'} |")
    lines.extend(["", "Per-case details:"])
    for result in results:
        evaluation = result.get("evaluation", {})
        lines.append(f"\n## {result.get('case_id', evaluation.get('case_id', 'unknown'))}: {evaluation.get('verdict', result.get('status', 'unavailable'))}")
        for check in evaluation.get("checks", []) if isinstance(evaluation, dict) else []:
            lines.append(f"- {check.get('name')}: {check.get('status')} — {check.get('detail')}")
    evaluation_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    usage = usage or {}
    mocked = run_kind.casefold().startswith("mock")
    calls = usage.get("calls")
    if calls is None:
        calls = sum(int(result.get("model_calls", 0)) for result in results)
    input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
    token_text = "unknown (mock calls do not provide token usage)" if mocked else "unknown (provider did not return token counts)"
    actual_calls = 0 if mocked else calls
    usage_lines = [
        f"# Usage report ({run_kind})", "", "Development report; do not submit as the final full-run usage report.",
        f"- Provider: {'mock' if mocked else usage.get('provider', 'configured provider')}",
        f"- Model names: {', '.join(sorted(usage.get('by_model', {}).keys())) if usage.get('by_model') else ('MockModelClient' if mocked else 'not reported')}",
        f"- Actual provider calls: {actual_calls}",
        f"- Mock calls: {calls if mocked else 0}",
        f"- Input tokens: {input_tokens if input_tokens is not None else token_text}",
        f"- Output tokens: {output_tokens if output_tokens is not None else token_text}",
        f"- Total tokens: {usage.get('total_tokens') if usage.get('total_tokens') is not None else token_text}",
        f"- Estimated cost USD: {usage.get('estimated_cost_usd') if usage.get('estimated_cost_usd') is not None else ('0 (no provider call)' if mocked else 'unknown')}",
        f"- Retries/latency: {json.dumps([{k: r.get(k) for k in ('retry_count', 'latency_ms')} for r in usage.get('records', [])], separators=(',', ':')) if usage.get('records') else ('not applicable to mock calls' if mocked else 'not reported')}",
        f"- Requests evaluated: {len(results)}",
    ]
    usage_path.write_text("\n".join(usage_lines) + "\n", encoding="utf-8", newline="\n")
    return evaluation_path, usage_path


def _check(name, passed, detail, details=None):
    status = passed if isinstance(passed, str) else "pass" if passed else "needs_review"
    return {"name": name, "status": status, "passed": status == "pass", "detail": detail, "details": details or []}


def _named(result, name):
    return any(row.get("name") == name and row.get("passed") is True for row in result.get("checks", []))


def _reasoning_ok(checks, name):
    return any(row.get("name") == name and row.get("status") == "pass" for row in checks)


def _has_feasibility(bundle):
    value = bundle.get("data_quality", {}).get("experiment_feasibility")
    return isinstance(value, dict) and value.get("status") in {"evaluated", "insufficient_explicit_inputs"}

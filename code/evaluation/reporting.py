"""Combine numerical and semantic evaluator findings for one case."""

from __future__ import annotations

import json
import os
import tempfile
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
        _check("comparison_and_causal_validity", _comparison_status(reasoning_checks), "Completed comparisons must exist and causal claims require audit support."),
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


def write_final_reports(
    directory: str | Path,
    results: list[dict[str, Any]],
    *,
    expected_case_ids: list[str],
    usage: dict[str, Any],
    provider: str,
    pricing_source: str,
    pricing_as_of: str,
    run_kind: str,
) -> tuple[Path, Path]:
    """Write 500-case evaluator and usage reports from one completed live run."""
    ordered = [str(case_id) for case_id in expected_case_ids]
    observed = [str(row.get("case_id", "")) for row in results]
    if run_kind != "live-final":
        raise ValueError("Final reports are only permitted for a live final run.")
    if len(ordered) != 500 or len(ordered) != len(set(ordered)) or observed != ordered:
        raise ValueError("Final reporting requires exactly one ordered result for each of the 500 scored cases.")
    incomplete = [row.get("case_id") for row in results if row.get("status") != "complete" or not isinstance(row.get("evaluation"), dict)]
    if incomplete:
        raise ValueError("Final reporting cannot include incomplete or mock results.")
    if not provider or not pricing_source or not pricing_as_of:
        raise ValueError("Provider and dated pricing provenance are required for final usage reporting.")

    counts = {key: 0 for key in ("pass", "needs_review", "fail")}
    lines = ["# Final evaluation report", "", "One evaluator verdict per scored request, generated from this run.", ""]
    for row in results:
        evaluation = row["evaluation"]
        verdict = evaluation.get("verdict", "fail")
        if verdict not in counts:
            verdict = "fail"
        counts[verdict] += 1
        lines.extend([f"## {row['case_id']}: {verdict}", ""])
        lines.append(f"- Execution status: {row.get('status')}")
        lines.append(f"- Numerical verdict: {row.get('numerical', {}).get('verdict', 'unavailable')}")
        reasoning = row.get("reasoning", {})
        lines.append(f"- Reasoning verdict: {reasoning.get('verdict', 'unavailable')}")
        for check in evaluation.get("checks", []):
            lines.append(f"- {check.get('name', 'check')}: {check.get('status', 'unavailable')} — {check.get('detail', '')}")
        plan = row.get("plan") or {}
        refs = plan.get("evidence_refs_json", [])
        lines.append(f"- Evidence references: {json.dumps(refs, ensure_ascii=False, separators=(',', ':'))}")
        lines.append(f"- Rationale: {plan.get('rationale', '')}")
        lines.append("")
    lines[3:3] = [f"Verdicts: pass={counts['pass']}, needs_review={counts['needs_review']}, fail={counts['fail']}", ""]

    records = usage.get("records", [])
    latencies = [int(item["latency_ms"]) for item in records if isinstance(item, dict) and item.get("latency_ms") is not None]
    by_model = usage.get("by_model", {})
    usage_lines = [
        "# Final model usage report", "",
        f"- Provider: {provider}",
        f"- Models: {', '.join(sorted(by_model)) if by_model else 'unknown'}",
        f"- Provider calls: {usage.get('calls', 'unknown')} ({usage.get('successful_calls', 'unknown')} successful; {usage.get('failed_calls', 'unknown')} failed)",
        f"- Requests: {usage.get('requests', 500)}",
        f"- Input tokens: {usage.get('input_tokens') if usage.get('input_tokens') is not None else 'unavailable from provider'}",
        f"- Output tokens: {usage.get('output_tokens') if usage.get('output_tokens') is not None else 'unavailable from provider'}",
        f"- Total tokens: {usage.get('total_tokens') if usage.get('total_tokens') is not None else 'unavailable from provider'}",
        f"- Average input tokens per request: {usage.get('average_input_tokens_per_request') if usage.get('average_input_tokens_per_request') is not None else 'unavailable'}",
        f"- Average output tokens per request: {usage.get('average_output_tokens_per_request') if usage.get('average_output_tokens_per_request') is not None else 'unavailable'}",
        f"- Estimated cost USD: {usage.get('estimated_cost_usd') if usage.get('estimated_cost_usd') is not None else 'unavailable'}",
        f"- Estimated cost per request USD: {usage.get('estimated_cost_per_request_usd') if usage.get('estimated_cost_per_request_usd') is not None else 'unavailable'}",
        f"- Cost basis: {usage.get('cost_basis', 'provider price metadata')}",
        f"- Actual billed cost USD: {usage.get('actual_billing_cost_usd') if usage.get('actual_billing_cost_usd') is not None else 'not returned by the model API; verify separately in the provider billing/usage console'}",
        "- Configured zero-price metadata is not proof of project tier or zero billing.",
        f"- Retry attempts: {usage.get('retry_attempts', 'unknown')}",
        f"- Latency: {sum(latencies) / len(latencies):.1f} ms mean across {len(latencies)} calls" if latencies else "- Latency: unavailable",
        f"- Pricing source: {pricing_source}",
        f"- Pricing as of: {pricing_as_of}",
        "",
        "## Per-model totals", "",
    ]
    for name, item in sorted(by_model.items()):
        usage_lines.append(f"- {name}: calls={item.get('calls', 'unknown')}, failed={item.get('failed_calls', 'unknown')}, retries={item.get('retry_attempts', 'unknown')}, input_tokens={item.get('input_tokens') if item.get('input_tokens') is not None else 'unavailable'}, output_tokens={item.get('output_tokens') if item.get('output_tokens') is not None else 'unavailable'}, estimated_cost_usd={item.get('estimated_cost_usd') if item.get('estimated_cost_usd') is not None else 'unavailable'}")

    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    evaluation_path, usage_path = root / "evaluation.md", root / "usage_report.md"
    _atomic_write_text(evaluation_path, "\n".join(lines) + "\n")
    _atomic_write_text(usage_path, "\n".join(usage_lines) + "\n")
    return evaluation_path, usage_path


def _atomic_write_text(path: Path, text: str) -> None:
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _check(name, passed, detail, details=None):
    status = passed if isinstance(passed, str) else "pass" if passed else "needs_review"
    return {"name": name, "status": status, "passed": status == "pass", "detail": detail, "details": details or []}


def _named(result, name):
    return any(row.get("name") == name and row.get("passed") is True for row in result.get("checks", []))


def _reasoning_ok(checks, name):
    return any(row.get("name") == name and row.get("status") == "pass" for row in checks)


def _comparison_status(checks):
    required = {
        "comparison_validity_matches_backend",
        "comparison_ids_grounded",
        "comparison_evidence_grounded",
        "causal_claim_requires_isolated_test",
    }
    by_name = {row.get("name"): row.get("status") for row in checks if isinstance(row, dict)}
    statuses = [by_name.get(name) for name in required]
    if all(status == "pass" for status in statuses):
        return "pass"
    if any(status in {"fail", "unsupported"} for status in statuses):
        return "fail"
    return "needs_review"


def _has_feasibility(bundle):
    value = bundle.get("data_quality", {}).get("experiment_feasibility")
    return isinstance(value, dict) and value.get("status") in {"evaluated", "insufficient_explicit_inputs"}

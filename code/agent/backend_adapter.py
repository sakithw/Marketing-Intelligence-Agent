"""Adapters for the pinned deterministic backend and injectable successor services.

This module never calculates campaign metrics. It normalizes field access and
keeps missing backend capabilities explicit so the reasoning layer cannot fill
gaps with fabricated evidence.
"""
from __future__ import annotations

import copy
import importlib
from dataclasses import dataclass
from typing import Any, Callable, Mapping


@dataclass(frozen=True)
class BackendServices:
    """Optional pure services supplied by the deterministic application layer.

    Signatures are ``candidate_metrics(bundle)``,
    ``comparison_metrics(bundle, comparison_id)``,
    ``comparison_validity(bundle, comparison_id)``, ``video_windows(bundle)``,
    ``creative_eligibility(bundle, ad_id, scope_id)``,
    ``experiment_feasibility(bundle, proposal_with_rollout_plan)``, and
    ``plan_validator(bundle, complete_candidate_plan)``.
    """

    candidate_metrics: Callable[[Mapping[str, Any]], Any] | None = None
    comparison_metrics: Callable[[Mapping[str, Any], str], Any] | None = None
    comparison_validity: Callable[[Mapping[str, Any], str], Any] | None = None
    video_windows: Callable[[Mapping[str, Any]], Any] | None = None
    creative_eligibility: Callable[[Mapping[str, Any], str, str], Any] | None = None
    experiment_feasibility: Callable[[Mapping[str, Any], Mapping[str, Any]], Any] | None = None
    plan_validator: Callable[[Mapping[str, Any], Mapping[str, Any]], Any] | None = None


def adapt_backend_bundle(bundle: Mapping[str, Any], services: BackendServices | None = None) -> dict[str, Any]:
    """Return a shallow, JSON-safe compatible view of an actual backend bundle."""
    result = dict(bundle)
    request = result.get("request") if isinstance(result.get("request"), Mapping) else {}
    result.setdefault("case_id", request.get("case_id"))
    result.setdefault("as_of", request.get("as_of"))
    services = services or BackendServices()

    candidate_rows = result.get("candidate_metrics")
    candidate_source = "bundle"
    if not isinstance(candidate_rows, list) and services.candidate_metrics is not None:
        try:
            candidate_rows = list(services.candidate_metrics(bundle))
            candidate_source = "injected_backend_service"
        except Exception as exc:
            candidate_rows = []
            candidate_source = "service_error:" + type(exc).__name__
    elif not isinstance(candidate_rows, list):
        try:
            function = getattr(importlib.import_module("backend.metrics"), "candidate_metrics")
            candidate_rows = list(function(bundle))
            candidate_source = "pinned_backend.metrics.candidate_metrics"
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            candidate_rows = []
            candidate_source = "unavailable"
    if isinstance(candidate_rows, Mapping): candidate_rows = list(candidate_rows.values())
    result["candidate_metrics"] = candidate_rows
    result["candidate_evidence_by_pair"] = _candidate_evidence(candidate_rows)

    comparison_ids = sorted({str(row.get("comparison_id")) for row in result.get("ab_tests", [])
                             if isinstance(row, Mapping) and row.get("comparison_id") is not None})
    metrics = result.get("comparison_results")
    comparison_source = "bundle" if isinstance(metrics, (Mapping, list)) else "unavailable"
    if not isinstance(metrics, (Mapping, list)) and services.comparison_metrics is not None:
        resolved: dict[str, Any] = {}
        try:
            for comparison_id in comparison_ids:
                value = services.comparison_metrics(bundle, comparison_id)
                if value is not None:
                    resolved[comparison_id] = value
            metrics = resolved
            comparison_source = "injected_backend_service"
        except Exception as exc:
            metrics = {}
            comparison_source = "service_error:" + type(exc).__name__
    result["comparison_results"] = _normalize_comparison_results(metrics)

    validity = result.get("comparison_validity")
    validity_source = "bundle" if isinstance(validity, (Mapping, list)) else "raw_assignments_only"
    if not isinstance(validity, (Mapping, list)) and services.comparison_validity is not None:
        resolved = {}
        try:
            for comparison_id in comparison_ids:
                value = services.comparison_validity(bundle, comparison_id)
                if value is not None: resolved[comparison_id] = value
            validity = resolved; validity_source = "injected_backend_service"
        except Exception as exc:
            validity = {}; validity_source = "service_error:" + type(exc).__name__
    result["comparison_validity"] = _normalize_comparison_validity(validity)

    windows = result.get("video_windows")
    window_source = "bundle" if isinstance(windows, (Mapping, list)) else "unavailable"
    if not isinstance(windows, (Mapping, list)) and services.video_windows is not None:
        try:
            windows = services.video_windows(bundle)
            window_source = "injected_backend_service"
        except Exception as exc:
            windows = []
            window_source = "service_error:" + type(exc).__name__
    result["video_windows"] = _normalize_video_windows(windows)
    feasibility = result.get("experiment_feasibility")
    if not isinstance(feasibility, Mapping):
        quality = result.get("data_quality") if isinstance(result.get("data_quality"), Mapping) else {}
        feasibility = quality.get("experiment_feasibility")
    if isinstance(feasibility, Mapping):
        result["experiment_feasibility"] = dict(feasibility)
        feasibility_source = "precomputed_backend_bundle"
    else:
        result["experiment_feasibility"] = None
        feasibility_source = "unavailable"
    result["backend_capabilities"] = {
        "candidate_metrics": candidate_source,
        "comparison_metrics": comparison_source,
        "comparison_validity_facts": validity_source,
        "video_windows": window_source,
        "creative_eligibility": "injected" if services.creative_eligibility else _eligibility_availability(),
        "experiment_feasibility": "injected" if services.experiment_feasibility else feasibility_source,
        "plan_validator": "injected" if services.plan_validator else _validator_availability(),
    }
    result["evidence_by_id"] = _evidence_index(result)
    return result


def validate_complete_plan(
    bundle: Mapping[str, Any], candidate: Mapping[str, Any], services: BackendServices | None = None,
) -> dict[str, Any] | None:
    """Use a structured backend verdict; return a complete validated plan only on pass.

    The pinned CODEX A validator returns ``verdict=pass`` and structured checks,
    but no normalized-plan field. Its validated candidate is already complete,
    so the adapter supplies that unchanged candidate as the normalized plan.
    """
    services = services or BackendServices()
    validator = services.plan_validator
    if validator is None:
        try:
            validator = getattr(importlib.import_module("evaluation.numerical"), "validate_plan")
        except (ImportError, AttributeError):
            return None
    try:
        result = validator(bundle, candidate)
    except Exception:
        return None
    if not isinstance(result, Mapping):
        return None
    explicit = result.get("normalized_plan", result.get("validated_plan"))
    valid = result.get("valid", result.get("is_valid")) is True
    if valid and isinstance(explicit, Mapping):
        return {"valid": True, "normalized_plan": copy.deepcopy(dict(explicit)), "backend_result": dict(result)}
    if result.get("verdict") == "pass" and _complete_plan(candidate):
        return {"valid": True, "normalized_plan": copy.deepcopy(dict(candidate)), "backend_result": dict(result)}
    return None


def candidate_pair_evidence(bundle: Mapping[str, Any], ad_id: Any, scope_id: Any) -> list[str]:
    pair = (str(ad_id), str(scope_id))
    return list(bundle.get("candidate_evidence_by_pair", {}).get(pair, []))


def _candidate_evidence(rows: Any) -> dict[tuple[str, str], list[str]]:
    output: dict[tuple[str, str], list[str]] = {}
    if isinstance(rows, Mapping): rows = list(rows.values())
    if not isinstance(rows, list):
        return output
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        scope = row.get("scope") if isinstance(row.get("scope"), Mapping) else {}
        pair = (str(row.get("ad_variant_id", row.get("ad_id", ""))), str(scope.get("scope_id", row.get("scope_id", ""))))
        ids = row.get("evidence_source_ids", row.get("source_ids", []))
        if isinstance(ids, (list, tuple, set)):
            output[pair] = sorted({str(source_id) for source_id in ids if source_id not in (None, "")})
    return output


def _normalize_comparison_results(value):
    if isinstance(value, Mapping):
        if "comparison_id" in value and "arm_id" in value:
            return {str(value["comparison_id"]): {str(value["arm_id"]): value}}
        return {str(key): _arms(item) for key, item in value.items()}
    if isinstance(value, list):
        result = {}
        for row in value:
            if isinstance(row, Mapping) and row.get("comparison_id") is not None and row.get("arm_id") is not None:
                result.setdefault(str(row["comparison_id"]), {})[str(row["arm_id"])] = dict(row)
        return result
    return {}


def _arms(value):
    if isinstance(value, Mapping):
        arms = value.get("arms")
        if isinstance(arms, Mapping): return dict(arms)
        possible = {key: item for key, item in value.items() if isinstance(item, Mapping)}
        if possible and all("primary" in item or "secondary" in item for item in possible.values()): return possible
    return {}


def _normalize_comparison_validity(value):
    if isinstance(value, Mapping): return {str(key): item for key, item in value.items()}
    if isinstance(value, list):
        return {str(row["comparison_id"]): dict(row) for row in value
                if isinstance(row, Mapping) and row.get("comparison_id") is not None}
    return {}


def _normalize_video_windows(value):
    if isinstance(value, Mapping):
        return [dict(row, delivery_id=str(key)) if isinstance(row, Mapping) else {"delivery_id": str(key), "window": row}
                for key, row in value.items()]
    if isinstance(value, list): return value
    return []


def _evidence_index(bundle: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    refs = bundle.get("evidence_refs", [])
    return {str(row.get("source_id")): row for row in refs
            if isinstance(row, Mapping) and row.get("source_id") not in (None, "")}


def _complete_plan(plan: Mapping[str, Any]) -> bool:
    try:
        contract = getattr(importlib.import_module("contracts.output"), "OUTPUT_COLUMNS")
    except (ImportError, AttributeError):
        contract = ("case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
                    "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale")
    return tuple(plan.keys()) == tuple(contract)


def _validator_availability() -> str:
    try:
        getattr(importlib.import_module("evaluation.numerical"), "validate_plan")
        return "pinned_backend.evaluation.numerical.validate_plan"
    except (ImportError, AttributeError):
        return "unavailable"


def _eligibility_availability() -> str:
    try:
        getattr(importlib.import_module("backend.eligibility"), "evaluate_creative_eligibility")
        return "pinned_backend.backend.eligibility.evaluate_creative_eligibility"
    except (ImportError, AttributeError):
        return "unavailable"

"""Conservative deterministic allocation baseline with explicit constraints.

This is the numeric backend layer, not the final AI agent. It never allocates
to peer ads, ineligible scopes, pending/unknown metrics, or a candidate that
fails the requested secondary constraint.
"""

from __future__ import annotations

from datetime import date
from collections import defaultdict
from decimal import Decimal, ROUND_DOWN
from typing import Any

from backend.metrics import CENT, ZERO, candidate_metrics, decimal_value, public_number
from contracts.output import empty_output_row


def _d(value: Any, default: Decimal | None = None) -> Decimal | None:
    result = decimal_value(value)
    return default if result is None else result


def _active_limit(bundle: dict[str, Any], ad_id: str, scope_id: str) -> dict[str, Any] | None:
    cutoff = date.fromisoformat(str(bundle["as_of"]))
    active = []
    for limit in bundle.get("ad_limits", []):
        if limit.get("ad_id") != ad_id or limit.get("scope_id") != scope_id:
            continue
        reported = date.fromisoformat(str(limit.get("reported_on")))
        effective = date.fromisoformat(str(limit.get("effective_on")))
        if reported <= cutoff and effective <= cutoff:
            active.append(limit)
    if not active:
        return None
    return max(active, key=lambda row: (str(row.get("effective_on")), str(row.get("reported_on")), str(row.get("limit_id"))))


def _candidate_index(bundle: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]], dict[str, dict[str, Any]]]:
    metrics = candidate_metrics(bundle)
    by_pair = {(row["ad_variant_id"], row["scope"]["scope_id"]): row for row in metrics}
    scopes = {str(row.get("scope_id")): row for row in bundle.get("scopes", []) if row.get("evidence_role") == "case_scope"}
    ads = {str(row.get("ad_id")): row for row in bundle.get("ads", []) if row.get("evidence_role") != "comparison_arm"}
    return metrics, by_pair, {"scopes": scopes, "ads": ads}  # type: ignore[return-value]


def _eligible_candidates(bundle: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    metrics, _, indexes = _candidate_index(bundle)
    request = bundle["request"]
    objective = request.get("objective")
    candidates: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for metric in metrics:
        ad_id = metric["ad_variant_id"]
        scope_id = metric["scope"]["scope_id"]
        scope = indexes["scopes"].get(scope_id, {})
        ad = indexes["ads"].get(ad_id, {})
        reason = None
        if scope.get("eligible") != 1:
            reason = "scope_not_eligible"
        elif ad.get("ad_source") != "campaign" or ad.get("campaign_id") != request.get("campaign_id"):
            reason = "ad_not_client_campaign"
        elif metric["primary"].get("status") != "confirmed":
            reason = "primary_evidence_not_confirmed"
        elif metric["secondary"].get("status") != "confirmed":
            reason = "secondary_evidence_not_confirmed"
        elif metric["secondary"].get("meets_limit") is not True:
            reason = "secondary_limit_not_passed"
        elif decimal_value(metric["primary"].get("spend_usd")) in (None, ZERO):
            reason = "no_historical_spend"
        elif objective == "cost_per_outcome" and decimal_value(metric["primary"].get("value")) is None:
            reason = "cost_per_outcome_unavailable"
        elif objective == "max_confirmed_outcomes" and decimal_value(metric["primary"].get("qualifying_outcomes")) in (None, ZERO):
            reason = "no_confirmed_outcomes_to_optimize"
        elif objective == "net_value" and decimal_value(metric["primary"].get("value")) is None:
            reason = "net_value_needs_interpretation_or_confirmed_value"
        elif objective == "net_value" and decimal_value(metric["primary"].get("value")) <= ZERO:
            reason = "historical_net_value_not_positive"
        if reason:
            excluded.append({"ad_variant_id": ad_id, "scope_id": scope_id, "reason": reason})
            continue
        pair_limit = _active_limit(bundle, ad_id, scope_id)
        scope_cap = _d(scope.get("max_spend_usd"))
        ad_cap = _d(pair_limit.get("max_spend_usd")) if pair_limit else None
        max_amounts = [x for x in (scope_cap, ad_cap) if x is not None]
        max_amount = min(max_amounts) if max_amounts else _d(request.get("budget_usd"), ZERO)
        primary = metric["primary"]
        hist_spend = _d(primary.get("spend_usd"), ZERO) or ZERO
        outcomes = Decimal(int(primary.get("qualifying_outcomes") or 0))
        capacity = pair_limit.get("remaining_capacity") if pair_limit else None
        capacity_cap = None
        if capacity is not None:
            capacity_count = Decimal(int(capacity))
            if capacity_count <= ZERO:
                max_amount = ZERO
            elif outcomes > ZERO:
                # Conservative conversion of outcome units to a spend cap using
                # this pair's observed spend per qualifying outcome.
                capacity_cap = (hist_spend * capacity_count / outcomes).quantize(CENT, rounding=ROUND_DOWN)
                max_amount = min(max_amount, capacity_cap)
        score = _score(metric, objective)
        if max_amount <= ZERO or score is None:
            excluded.append({"ad_variant_id": ad_id, "scope_id": scope_id, "reason": "zero_capacity_or_unrankable"})
            continue
        candidates.append({
            "metric": metric,
            "scope": scope,
            "ad": ad,
            "limit": pair_limit,
            "max_amount_usd": max_amount.quantize(CENT, rounding=ROUND_DOWN),
            "capacity_cap_usd": capacity_cap,
            "score": score,
        })
    candidates.sort(key=lambda row: _sort_key(row, objective))
    return candidates, excluded


def _score(metric: dict[str, Any], objective: str) -> Decimal | None:
    primary = metric["primary"]
    value = decimal_value(primary.get("value"))
    spend = decimal_value(primary.get("spend_usd"))
    outcomes = decimal_value(primary.get("qualifying_outcomes"))
    if objective == "cost_per_outcome":
        return None if value is None else Decimal(1) / value if value > ZERO else None
    if objective == "net_value":
        return None if value is None or spend in (None, ZERO) else value / spend
    if objective == "max_confirmed_outcomes":
        return None if outcomes is None or spend in (None, ZERO) else outcomes / spend
    return None


def _sort_key(candidate: dict[str, Any], objective: str) -> tuple[Any, ...]:
    metric = candidate["metric"]
    score = candidate["score"]
    if objective == "cost_per_outcome":
        primary_tie = decimal_value(metric["primary"].get("value")) or Decimal("Infinity")
        return (-score, primary_tie, metric["ad_variant_id"], metric["scope"]["scope_id"])
    return (-score, metric["ad_variant_id"], metric["scope"]["scope_id"])


def rank_feasible_candidates(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ranked, individually feasible ad/scope candidates for agent use."""
    candidates, _ = _eligible_candidates(bundle)
    return [
        {
            "ad_variant_id": c["metric"]["ad_variant_id"],
            "scope": dict(c["metric"]["scope"]),
            "max_allocation_usd": public_number(c["max_amount_usd"]),
            "objective_score": public_number(c["score"]),
            "decision_metrics": c["metric"],
            "capacity_estimate_used": c["capacity_cap_usd"] is not None,
        }
        for c in candidates
    ]


def _full_budget_alternatives(bundle: dict[str, Any], candidates: list[dict[str, Any]], budget: Decimal) -> list[dict[str, Any]]:
    question = str(bundle["request"].get("question") or "").casefold()
    if "full-budget alternatives" not in question and "full budget alternatives" not in question:
        return []
    if "project whole qualifying outcomes" not in question:
        return []
    options: list[dict[str, Any]] = []
    for candidate in candidates:
        metric = candidate["metric"]
        primary = metric["primary"]
        instructions = primary.get("net_value_instructions") or {}
        unit = decimal_value(instructions.get("unit_contribution_usd"))
        incentive = decimal_value(instructions.get("incentive_cost_usd")) or ZERO
        if instructions.get("requires_agent_interpretation") or unit is None:
            continue
        if candidate["max_amount_usd"] < budget:
            continue
        spend = decimal_value(primary.get("spend_usd")) or ZERO
        count = Decimal(int(primary.get("qualifying_outcomes") or 0))
        if spend <= ZERO or count <= ZERO:
            continue
        projected = int((budget * count / spend).to_integral_value(rounding=ROUND_DOWN))
        net = Decimal(projected) * (unit - incentive) - budget
        if net > ZERO:
            options.append({"candidate": candidate, "projected_outcomes": projected, "projected_net_value": net})
    return sorted(options, key=lambda x: (-x["projected_net_value"], x["candidate"]["metric"]["ad_variant_id"], x["candidate"]["metric"]["scope"]["scope_id"]))


def plan_budget(bundle: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic numerical-baseline plan with the official 8 keys."""
    request = bundle["request"]
    case_id = str(bundle["case_id"])
    budget = _d(request.get("budget_usd"), ZERO) or ZERO
    budget = budget.quantize(CENT, rounding=ROUND_DOWN)
    metrics, _, _ = _candidate_index(bundle)
    row = empty_output_row(case_id, public_number(budget))
    row["decision_metrics_json"] = [
        {k: v for k, v in metric.items() if k not in ("candidate_status", "evidence_source_ids")}
        for metric in metrics
    ]
    candidates, excluded = _eligible_candidates(bundle)
    allocations: list[dict[str, Any]] = []
    evidence_ids: set[str] = {case_id, str(request.get("campaign_id"))}
    rationale_parts: list[str] = ["Numerical development baseline; CODEX B's reasoning layer may add grounded creative/comparison interpretation."]
    objective = str(request.get("objective"))
    if budget > ZERO and candidates:
        full_options = _full_budget_alternatives(bundle, candidates, budget) if objective == "net_value" else []
        if full_options:
            chosen = full_options[0]
            candidate = chosen["candidate"]
            metric = candidate["metric"]
            allocations.append({"ad_variant_id": metric["ad_variant_id"], "scope": {"scope_id": metric["scope"]["scope_id"]}, "allocation_usd": public_number(budget)})
            for source_id in metric.get("evidence_source_ids", []):
                evidence_ids.add(source_id)
            # Report the selected allocation's projected primary metric while
            # retaining the observed qualifying counts in additional fields.
            projected_metric = {
                "ad_variant_id": metric["ad_variant_id"], "scope": dict(metric["scope"]),
                "primary": {"name": "net_value", "value": public_number(chosen["projected_net_value"]), "unit": "USD", "status": "projected", "projected_qualifying_outcomes": chosen["projected_outcomes"], "reservation_usd": public_number(budget), "observed_spend_usd": metric["primary"].get("spend_usd"), "observed_qualifying_outcomes": metric["primary"].get("qualifying_outcomes")},
                "secondary": dict(metric["secondary"]),
            }
            row["decision_metrics_json"] = [m for m in row["decision_metrics_json"] if (m.get("ad_variant_id"), m.get("scope", {}).get("scope_id")) != (metric["ad_variant_id"], metric["scope"]["scope_id"])]
            row["decision_metrics_json"].append(projected_metric)
            rationale_parts.append(f"Selected the highest positive request-specified full-budget projection (${public_number(chosen['projected_net_value'])} net).")
        else:
            remaining = budget
            scope_used: dict[str, Decimal] = defaultdict(lambda: ZERO)
            scope_caps: dict[str, Decimal] = {}
            for candidate in candidates:
                metric = candidate["metric"]
                scope_id = metric["scope"]["scope_id"]
                cap = _d(candidate["scope"].get("max_spend_usd"))
                if cap is None:
                    cap = budget
                scope_caps[scope_id] = cap
                available_in_scope = max(ZERO, cap - scope_used[scope_id])
                amount = min(remaining, candidate["max_amount_usd"], available_in_scope).quantize(CENT, rounding=ROUND_DOWN)
                if amount <= ZERO:
                    continue
                allocations.append({"ad_variant_id": metric["ad_variant_id"], "scope": {"scope_id": scope_id}, "allocation_usd": public_number(amount)})
                scope_used[scope_id] += amount
                remaining -= amount
                evidence_ids.update(metric.get("evidence_source_ids", []))
                if remaining <= ZERO:
                    break
            if allocations:
                rationale_parts.append(f"Ranked feasible placements by the request's {objective} evidence and applied scope, ad, capacity, secondary, and budget limits.")
    if allocations:
        row["allocations_json"] = allocations
        allocated = sum((_d(x["allocation_usd"], ZERO) or ZERO for x in allocations), ZERO)
        row["unallocated_budget_usd"] = public_number(max(ZERO, budget - allocated))
    else:
        row["unallocated_budget_usd"] = public_number(budget)
        rationale_parts.append("No candidate had confirmed primary and secondary evidence that passed all hard eligibility and capacity checks; the budget remains unallocated.")

    sources = {str(ref.get("source_id")): ref for ref in bundle.get("evidence_refs", [])}
    chosen_refs = [sources[sid] for sid in sorted(evidence_ids) if sid in sources]
    row["evidence_refs_json"] = chosen_refs
    row["creative_recommendations_json"] = []
    row["comparisons_json"] = []
    if bundle.get("data_quality", {}).get("warnings"):
        rationale_parts.append("See data_quality warnings in the case bundle; unresolved evidence is not used to justify spend.")
    row["rationale"] = " ".join(rationale_parts)
    return row

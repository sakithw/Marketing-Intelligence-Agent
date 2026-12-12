"""Deterministic comparison metrics and conservative test-feasibility estimates."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_DOWN
from typing import Any

from backend.metrics import ZERO, decimal_value, public_number, request_unit_values


def calculate_comparison_metrics(bundle: dict[str, Any], comparison_id: str) -> dict[str, Any]:
    """Calculate cutoff-visible primary/secondary metrics for each assigned arm.

    Assignment notes and audit details remain in bundle['ab_tests']; this result
    contains only deterministic per-arm metric summaries and their source IDs.
    """
    request = bundle.get("request", {})
    try:
        cutoff = date.fromisoformat(str(bundle.get("as_of")))
    except ValueError:
        cutoff = date.min
    deliveries = {str(row.get("delivery_id")): row for row in bundle.get("deliveries", []) if row.get("delivery_id")}
    outcomes = _latest_by_key(bundle.get("outcomes", []), ("delivery_id", "event", "stage"), cutoff)
    secondary = _latest_by_key(bundle.get("secondary_metrics", []), ("delivery_id", "metric", "window_days"), cutoff)
    assignments: dict[str, set[str]] = {}
    for row in bundle.get("ab_tests", []):
        if str(row.get("comparison_id")) != str(comparison_id):
            continue
        if _date(row.get("reported_on")) and _date(row.get("reported_on")) > cutoff:
            continue
        delivery_id = str(row.get("delivery_id", ""))
        delivery = deliveries.get(delivery_id)
        if not delivery or (_date(delivery.get("delivery_date")) or date.max) > cutoff:
            continue
        assignments.setdefault(str(row.get("arm_id", "unknown")), set()).add(delivery_id)

    result: dict[str, Any] = {}
    for arm_id, delivery_ids in sorted(assignments.items()):
        arm_deliveries = [deliveries[did] for did in sorted(delivery_ids)]
        spend = sum((decimal_value(row.get("spend_usd")) or ZERO for row in arm_deliveries), ZERO)
        report_rows = [outcomes.get((did, request.get("success_event"), "outcome")) for did in delivery_ids]
        report_rows = [row for row in report_rows if row is not None]
        settled_outcomes = [row for row in report_rows if row.get("count") is not None and _settled(row, cutoff)]
        all_outcomes_settled = len(settled_outcomes) == len(arm_deliveries) and len(arm_deliveries) > 0
        outcome_count = sum(int(row["count"]) for row in settled_outcomes)
        objective = request.get("objective")
        if not all_outcomes_settled:
            primary_value, primary_status = None, "pending" if report_rows else "unavailable"
        elif objective == "cost_per_outcome":
            primary_value, primary_status = (spend / Decimal(outcome_count), "confirmed") if outcome_count else (None, "unavailable")
        elif objective == "max_confirmed_outcomes":
            primary_value, primary_status = Decimal(outcome_count), "confirmed"
        else:
            values = request_unit_values(request)
            incentive = decimal_value(request.get("incentive_cost_usd")) or ZERO
            question = str(request.get("question") or "").casefold()
            subtract = "subtract the per-order incentive" in question or "subtract the per-order" in question
            ad_by_id = {str(row.get("ad_id")): row for row in bundle.get("ads", [])}
            computed = ZERO
            interpretable = True
            for delivery, report in zip(arm_deliveries, [outcomes.get((str(d.get("delivery_id")), request.get("success_event"), "outcome")) for d in arm_deliveries]):
                unit = values.get(str(delivery.get("ad_id")), decimal_value(request.get("outcome_value_usd")))
                if unit is None or report is None or report.get("count") is None:
                    interpretable = False
                    break
                computed += Decimal(int(report["count"])) * (unit - (incentive if subtract else ZERO))
            primary_value, primary_status = (computed - spend, "confirmed") if interpretable and all_outcomes_settled else (None, "unavailable")
        primary = {"name": objective, "value": public_number(primary_value), "unit": "count" if objective == "max_confirmed_outcomes" else "USD", "status": primary_status, "spend_usd": public_number(spend), "qualifying_outcomes": outcome_count if all_outcomes_settled else None}

        secondary_rows = [secondary.get((did, request.get("secondary_metric"), w)) for did in delivery_ids for w in _windows(secondary, did, request.get("secondary_metric"))]
        secondary_rows = [row for row in secondary_rows if row is not None]
        windows = {row.get("window_days") for row in secondary_rows}
        sec_settled = len(secondary_rows) == len(arm_deliveries) and bool(arm_deliveries) and len(windows) == 1 and all(row.get("numerator") is not None and row.get("denominator") not in (None, 0) and _settled(row, cutoff) for row in secondary_rows)
        numerator = sum(int(row.get("numerator") or 0) for row in secondary_rows)
        denominator = sum(int(row.get("denominator") or 0) for row in secondary_rows)
        sec_value = Decimal(100) * numerator / denominator if sec_settled and denominator else None
        limit = decimal_value(request.get("secondary_limit_pct"))
        operator = request.get("secondary_operator")
        meets = (sec_value <= limit if operator == "<=" else sec_value >= limit if operator == ">=" else None) if sec_value is not None and limit is not None else None
        sec_metric = {"name": request.get("secondary_metric"), "value": public_number(sec_value), "unit": "percent", "status": "confirmed" if sec_settled else "pending" if secondary_rows else "unavailable", "numerator": numerator if sec_settled else None, "denominator": denominator if sec_settled else None, "window_days": next(iter(windows)) if len(windows) == 1 else None, "operator": operator, "limit": public_number(limit), "meets_limit": meets}
        evidence_ids = sorted({str(did) for did in delivery_ids} | {str(row.get("report_id")) for row in report_rows + secondary_rows if row.get("report_id")})
        result[arm_id] = {"arm_id": arm_id, "delivery_ids": sorted(delivery_ids), "primary": primary, "secondary": sec_metric, "evidence_source_ids": evidence_ids, "reporting_cutoff": str(cutoff)}
    return result


def calculate_all_comparison_metrics(bundle: dict[str, Any]) -> dict[str, dict[str, Any]]:
    comparison_ids = sorted({str(row.get("comparison_id")) for row in bundle.get("ab_tests", []) if row.get("comparison_id")})
    return {comparison_id: calculate_comparison_metrics(bundle, comparison_id) for comparison_id in comparison_ids}


def comparison_validity(bundle: dict[str, Any], comparison_id: str) -> dict[str, Any]:
    """Return deterministic assignment-integrity facts for one cutoff-visible test."""
    cutoff = _date(bundle.get("as_of")) or date.min
    rows = [row for row in bundle.get("ab_tests", []) if isinstance(row, dict)
            and str(row.get("comparison_id")) == str(comparison_id)
            and (not _date(row.get("reported_on")) or _date(row.get("reported_on")) <= cutoff)]
    if not rows:
        return {"status": "unavailable", "audit_flags": [], "delivery_ids": []}
    known = {str(row.get("delivery_id")) for row in bundle.get("deliveries", [])
             if isinstance(row, dict) and row.get("delivery_id")
             and (_date(row.get("delivery_date")) or date.max) <= cutoff}
    arms_by_delivery: dict[str, set[str]] = {}
    flags: set[str] = set()
    for row in rows:
        delivery_id = str(row.get("delivery_id", ""))
        if not delivery_id or delivery_id not in known:
            flags.add("assignment_delivery_outside_case_bundle")
        if delivery_id:
            arms_by_delivery.setdefault(delivery_id, set()).add(str(row.get("arm_id", "unknown")))
    if any(len(arms) > 1 for arms in arms_by_delivery.values()):
        flags.add("delivery_assigned_to_multiple_arms")
    return {"status": "invalid" if flags else "audited", "audit_flags": sorted(flags),
            "delivery_ids": sorted(arms_by_delivery), "reporting_cutoff": str(cutoff),
            "assignment_count": len(rows)}


def delivered_video_windows(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Return explicit delivery windows only; never infer them from segment bounds."""
    supplied = bundle.get("video_windows")
    if isinstance(supplied, list):
        return [dict(row) for row in supplied if isinstance(row, dict)]
    fields = ("window_start_seconds", "window_end_seconds", "window_start_ms", "window_end_ms")
    return [{"delivery_id": row.get("delivery_id"), **{key: row.get(key) for key in fields}}
            for row in bundle.get("deliveries", []) if isinstance(row, dict)
            and any(row.get(key) is not None for key in fields)]


def estimate_experiment_feasibility(bundle: dict[str, Any], rollout_plan: dict[str, Any] | None = None) -> dict[str, Any]:
    """Expose estimates only where the request explicitly supplies parameters.

    Missing arm costs, fees, duration, reporting delay, or test allowance stay
    null. No rate, duration, or cost is inferred from historical performance.
    """
    request = bundle.get("request", {})
    text = str(request.get("question") or "")
    lower = text.casefold()
    arm_costs = _explicit_arm_costs(text)
    fee_match = re.search(r"\$\s*(\d+(?:\.\d{1,2})?)\s*(?:one[- ]time|setup|test)\s*(?:fee|charge|cost)", text, re.I)
    if fee_match is None:
        fee_match = re.search(r"(?:one[- ]time|setup|test)\s*(?:fee|charge|cost)\s*(?:of\s*)?\$\s*(\d+(?:\.\d{1,2})?)", text, re.I)
    fee = decimal_value(fee_match.group(1)) if fee_match else None
    total_cost = sum(arm_costs, ZERO) + (fee or ZERO) if len(arm_costs) >= 2 else None
    duration = _duration_days(text, ("delivery", "run", "test"))
    reporting_delay = _duration_days(text, ("reporting", "settlement", "maturation", "review"))
    deadline = _date(request.get("decision_deadline"))
    as_of = _date(bundle.get("as_of"))
    start_date = _date(request.get("earliest_test_start"))
    if start_date is None:
        explicit = re.search(r"(?:start|starting|begin|begins)\s+(?:on\s+)?(20\d{2}-\d{2}-\d{2})", text, re.I)
        start_date = _date(explicit.group(1)) if explicit else None
    final_date = start_date + timedelta(days=duration + reporting_delay) if start_date and duration is not None and reporting_delay is not None else None
    plan = rollout_plan or {}
    allocated = sum((decimal_value(x.get("allocation_usd")) or ZERO for x in plan.get("allocations_json", []) if isinstance(x, dict)), ZERO)
    budget = decimal_value(request.get("budget_usd"))
    rollout_residual = max(ZERO, budget - allocated) if budget is not None else None
    test_budget = _explicit_test_budget(bundle)
    available = min(x for x in (rollout_residual, test_budget) if x is not None) if any(x is not None for x in (rollout_residual, test_budget)) else None
    fits_budget = total_cost <= available if total_cost is not None and available is not None else None
    fits_deadline = final_date <= deadline if final_date is not None and deadline is not None else None
    eligibility = _test_eligibility(bundle)
    return {
        "status": "evaluated" if total_cost is not None or deadline is not None else "insufficient_explicit_inputs",
        "arm_costs_usd": [public_number(x) for x in arm_costs] if arm_costs else None,
        "arm_cost_source": "explicit request text" if arm_costs else None,
        "one_time_fee_usd": public_number(fee),
        "estimated_cost_usd": public_number(total_cost),
        "rollout_spend_usd": public_number(allocated),
        "rollout_residual_usd": public_number(rollout_residual),
        "test_budget_usd": public_number(test_budget),
        "available_for_test_usd": public_number(available),
        "budget_headroom_after_test_usd": public_number(available - total_cost) if available is not None and total_cost is not None else None,
        "earliest_start_date": start_date.isoformat() if start_date else None,
        "required_delivery_days": duration,
        "reporting_delay_days": reporting_delay,
        "delivery_and_reporting_days": duration + reporting_delay if duration is not None and reporting_delay is not None else None,
        "final_evidence_date": final_date.isoformat() if final_date else None,
        "decision_deadline": deadline.isoformat() if deadline else None,
        "fits_budget": fits_budget,
        "fits_deadline": fits_deadline,
        "eligibility": eligibility,
        "eligible": eligibility.get("eligible"),
        "assumptions": ["Only explicitly stated costs, durations, dates, and limits are used."],
    }


def _latest_by_key(rows, fields, cutoff):
    latest = {}
    for row in rows:
        if not isinstance(row, dict) or (_date(row.get("reported_on")) or date.max) > cutoff:
            continue
        key = tuple(row.get(k) for k in fields)
        old = latest.get(key)
        if old is None or str(old.get("reported_on")) < str(row.get("reported_on")):
            latest[key] = row
    return latest


def _date(value):
    try:
        return date.fromisoformat(str(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _settled(row, cutoff):
    settlement = _date(row.get("settles_on"))
    return not row.get("settles_on") or (settlement is not None and settlement <= cutoff)


def _windows(latest, delivery_id, metric):
    return [key[2] for key in latest if key[0] == delivery_id and key[1] == metric]


def _explicit_arm_costs(text):
    pair_patterns = (
        r"(?:control|first|arm\s*a)\s+arm[^$]{0,20}\$\s*(\d+(?:\.\d{1,2})?).{0,80}?(?:treatment|second|arm\s*b)\s+arm[^$]{0,20}\$\s*(\d+(?:\.\d{1,2})?)",
        r"\$\s*(\d+(?:\.\d{1,2})?)\s+for\s+(?:the\s+)?(?:control|first)\s+arm.{0,80}?\$\s*(\d+(?:\.\d{1,2})?)\s+for\s+(?:the\s+)?(?:treatment|second)\s+arm",
    )
    for pattern in pair_patterns:
        pair = re.search(pattern, text, re.I)
        if pair:
            return [decimal_value(pair.group(1)), decimal_value(pair.group(2))]
    patterns = (r"\$\s*(\d+(?:\.\d{1,2})?)\s*(?:of\s+)?media\s+(?:for|per)\s+each\s+arm", r"\$\s*(\d+(?:\.\d{1,2})?)\s+per\s+arm", r"each\s+arm\s+(?:costs?|gets?)\s+\$\s*(\d+(?:\.\d{1,2})?)")
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return [decimal_value(match.group(1)), decimal_value(match.group(1))]
    found = [decimal_value(value) for value in re.findall(r"\$\s*(\d+(?:\.\d{1,2})?)\s*(?:for|on)\s+(?:the\s+)?(?:control|treatment|test|experiment)?\s*arm", text, re.I)]
    return found if len(found) >= 2 else []


def _duration_days(text, concepts):
    names = "|".join(re.escape(x) for x in concepts)
    number_names = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14}
    match = re.search(r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fourteen)\s*(?:calendar\s+)?days?\s+(?:of\s+)?(?:" + names + r")", text, re.I)
    if not match:
        return None
    return int(match.group(1)) if match.group(1).isdigit() else number_names[match.group(1).casefold()]


def _explicit_test_budget(bundle):
    text = "\n".join(str(x) for x in (bundle.get("request", {}).get("question"), bundle.get("brief")) if x)
    match = re.search(r"(?:testing|test|experiment)\s+(?:allowance|budget|cap)(?:\s+of)?\s*(?:up to\s*)?(?:USD\s*)?\$?\s*(\d+(?:\.\d{1,2})?)", text, re.I)
    return decimal_value(match.group(1)) if match else None


def _test_eligibility(bundle):
    eligible = [s for s in bundle.get("scopes", []) if s.get("evidence_role") == "case_scope" and s.get("eligible") == 1]
    return {"eligible_scope_ids": sorted(str(s.get("scope_id")) for s in eligible), "status": "scopes_available" if eligible else "no_eligible_scopes", "eligible": None, "client_restrictions": "not structurally encoded; requires case-specific review"}

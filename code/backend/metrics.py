"""Deterministic, cutoff-aware metric calculations for candidate placements."""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any


ZERO = Decimal("0")
CENT = Decimal("0.01")


def decimal_value(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return result if result.is_finite() else None


def public_number(value: Decimal | None) -> float | int | None:
    if value is None:
        return None
    rounded = value.quantize(CENT)
    if rounded == rounded.to_integral_value():
        return int(rounded)
    return float(rounded)


def request_unit_values(request: dict[str, Any]) -> dict[str, Decimal]:
    """Find unambiguous per-ad signed values explicitly stated in request text."""
    text = str(request.get("question") or "")
    pattern = re.compile(r"\$\s*(\d+(?:\.\d{1,2})?)\s*(?:per\s+(?:qualifying\s+)?(?:unit|order|outcome)\s*)?for\s+(ad_\d+)", re.I)
    values: dict[str, Decimal] = {}
    for amount, ad_id in pattern.findall(text):
        parsed = decimal_value(amount)
        if parsed is not None:
            values[ad_id] = parsed
    common = decimal_value(request.get("outcome_value_usd"))
    if common is not None:
        return defaultdict(lambda: common, values)  # type: ignore[return-value]
    return values


def _metric_status(records: list[dict[str, Any]], value_field: str) -> str:
    if not records:
        return "unavailable"
    states = [str(row.get("status") or "unavailable") for row in records]
    if all(state == "confirmed" for state in states):
        return "confirmed"
    if all(state == "pending" for state in states):
        return "pending"
    if "partial_window" in states or "confirmed" in states:
        return "partial_window"
    if "pending" in states:
        return "pending"
    return "unavailable"


def summarize_candidate(bundle: dict[str, Any], scope: dict[str, Any], ad: dict[str, Any]) -> dict[str, Any]:
    """Calculate historical primary/secondary metrics for one case ad/scope pair."""
    request = bundle["request"]
    case_deliveries = [
        row for row in bundle["deliveries"]
        if row.get("evidence_role") == "case_scope"
        and row.get("scope_id") == scope.get("scope_id")
        and row.get("ad_id") == ad.get("ad_id")
    ]
    spend = sum((decimal_value(row.get("spend_usd")) or ZERO for row in case_deliveries), ZERO)
    outcomes_by_delivery: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in bundle["outcomes"]:
        if row.get("is_latest") and row.get("event") == request.get("success_event") and row.get("stage") == "outcome":
            outcomes_by_delivery[str(row.get("delivery_id"))].append(row)
    relevant_outcomes = [row for delivery in case_deliveries for row in outcomes_by_delivery.get(str(delivery.get("delivery_id")), [])]
    counts = [row for row in relevant_outcomes if row.get("count") is not None and row.get("status") in ("confirmed", "partial_window")]
    confirmed_count = sum(int(row["count"]) for row in counts)
    primary_status = _metric_status(relevant_outcomes, "count")
    # Missing report rows are not zero; mark the aggregate incomplete.
    if len(relevant_outcomes) < len(case_deliveries):
        primary_status = "partial_window" if relevant_outcomes else "unavailable"
    objective = request.get("objective")
    primary_value: Decimal | None
    primary_unit = "USD"
    net_instructions: dict[str, Any] | None = None
    if objective == "max_confirmed_outcomes":
        primary_value = Decimal(confirmed_count) if primary_status == "confirmed" else None
        primary_unit = "count"
    elif objective == "net_value":
        values = request_unit_values(request)
        unit_value = values.get(str(ad.get("ad_id")), decimal_value(request.get("outcome_value_usd")))
        incentive = decimal_value(request.get("incentive_cost_usd")) or ZERO
        instruction = str(request.get("question") or "").casefold()
        subtract_incentive = "subtract the per-order incentive" in instruction or "subtract the per-order" in instruction
        requires_interpretation = unit_value is None or (incentive != ZERO and not subtract_incentive)
        if unit_value is not None and primary_status == "confirmed" and not requires_interpretation:
            primary_value = Decimal(confirmed_count) * (unit_value - incentive) - spend
        else:
            primary_value = None
        net_instructions = {
            "unit_contribution_usd": public_number(unit_value),
            "incentive_cost_usd": public_number(incentive),
            "incentive_treatment_explicit": subtract_incentive,
            "requires_agent_interpretation": requires_interpretation,
            "original_instruction": request.get("question"),
        }
        primary_unit = "USD"
    else:
        primary_value = (spend / Decimal(confirmed_count)) if primary_status == "confirmed" and confirmed_count > 0 else None
        if primary_status == "confirmed" and confirmed_count == 0:
            primary_status = "unavailable"

    secondary_rows = [
        row for row in bundle["secondary_metrics"]
        if row.get("is_latest") and row.get("delivery_id") in {delivery.get("delivery_id") for delivery in case_deliveries}
        and row.get("metric") == request.get("secondary_metric")
    ]
    windows = {row.get("window_days") for row in secondary_rows}
    numerator = sum(int(row["numerator"]) for row in secondary_rows if row.get("numerator") is not None)
    denominator = sum(int(row["denominator"]) for row in secondary_rows if row.get("denominator") is not None)
    secondary_status = _metric_status(secondary_rows, "numerator")
    if len(secondary_rows) < len(case_deliveries):
        secondary_status = "partial_window" if secondary_rows else "unavailable"
    if len(windows) > 1:
        secondary_status = "unavailable"
    if any(row.get("denominator") in (None, 0) for row in secondary_rows):
        secondary_status = "unavailable"
    secondary_value = (Decimal(numerator) * Decimal(100) / Decimal(denominator)) if denominator > 0 and secondary_status == "confirmed" else None
    limit = decimal_value(request.get("secondary_limit_pct"))
    operator = request.get("secondary_operator")
    meets_limit: bool | None = None
    if secondary_value is not None and limit is not None:
        if operator == "<=":
            meets_limit = secondary_value <= limit
        elif operator == ">=":
            meets_limit = secondary_value >= limit
    if len(windows) > 1:
        secondary_status = "unavailable"

    evidence_ids = sorted({
        str(row.get("report_id")) for row in relevant_outcomes + secondary_rows if row.get("report_id")
    } | {str(row.get("delivery_id")) for row in case_deliveries if row.get("delivery_id")})
    primary = {
        "name": str(objective), "value": public_number(primary_value), "unit": primary_unit,
        "status": primary_status, "spend_usd": public_number(spend),
        "qualifying_outcomes": confirmed_count if primary_status != "pending" else None,
    }
    if net_instructions is not None:
        primary["net_value_instructions"] = net_instructions
    secondary = {
        "name": str(request.get("secondary_metric")), "value": public_number(secondary_value),
        "unit": "percent", "status": secondary_status,
        "numerator": numerator if secondary_status in ("confirmed", "partial_window") else None,
        "denominator": denominator if secondary_status in ("confirmed", "partial_window") else None,
        "window_days": next(iter(windows)) if len(windows) == 1 else None,
        "operator": operator, "limit": public_number(limit), "meets_limit": meets_limit,
    }
    return {
        "ad_variant_id": str(ad.get("ad_id")),
        "scope": {"scope_id": str(scope.get("scope_id"))},
        "primary": primary,
        "secondary": secondary,
        "candidate_status": "eligible" if scope.get("eligible") == 1 else "ineligible",
        "evidence_source_ids": evidence_ids,
    }


def candidate_metrics(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    request = bundle["request"]
    campaign_id = request.get("campaign_id")
    case_scopes = [scope for scope in bundle["scopes"] if scope.get("evidence_role") == "case_scope"]
    client_ads = [
        ad for ad in bundle["ads"]
        if ad.get("evidence_role") != "comparison_arm"
        and ad.get("ad_source") == "campaign" and ad.get("campaign_id") == campaign_id
    ]
    return [summarize_candidate(bundle, scope, ad) for scope in case_scopes for ad in client_ads]

"""Independent mechanical validation for a numerical baseline plan."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Any

from backend.metrics import CENT, ZERO, decimal_value, public_number, request_unit_values
from contracts.output import OUTPUT_COLUMNS


def _check(name: str, passed: bool, severity: str, detail: str, evidence: list[str] | None = None) -> dict[str, Any]:
    return {"name": name, "passed": bool(passed), "severity": severity, "detail": detail, "evidence_ids": evidence or []}


def _latest(rows: list[dict[str, Any]], fields: tuple[str, ...], as_of: date, report_field: str = "reported_on") -> dict[tuple[Any, ...], dict[str, Any]]:
    result: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        try:
            reported = date.fromisoformat(str(row.get(report_field)))
        except (ValueError, TypeError):
            continue
        if reported > as_of:
            continue
        key = tuple(row.get(field) for field in fields)
        previous = result.get(key)
        if previous is None or str(previous.get(report_field)) < str(row.get(report_field)):
            result[key] = row
    return result


def _recompute(bundle: dict[str, Any], ad_id: str, scope_id: str) -> dict[str, Any]:
    """Recalculate from source records without calling the optimizer metrics."""
    req = bundle["request"]
    cutoff = date.fromisoformat(str(bundle["as_of"]))
    deliveries = []
    for row in bundle.get("deliveries", []):
        if row.get("evidence_role") != "case_scope" or row.get("scope_id") != scope_id or row.get("ad_id") != ad_id:
            continue
        try:
            delivery_date = date.fromisoformat(str(row.get("delivery_date")))
        except (TypeError, ValueError):
            continue
        if delivery_date <= cutoff:
            deliveries.append(row)
    spent = sum((decimal_value(row.get("spend_usd")) or ZERO for row in deliveries), ZERO)
    delivery_ids = {row.get("delivery_id") for row in deliveries}
    out_latest = _latest(bundle.get("outcomes", []), ("delivery_id", "event", "stage"), cutoff)
    sec_latest = _latest(bundle.get("secondary_metrics", []), ("delivery_id", "metric", "window_days"), cutoff)
    out_rows = [out_latest[(did, req.get("success_event"), "outcome")] for did in delivery_ids if (did, req.get("success_event"), "outcome") in out_latest]
    sec_rows = [row for key, row in sec_latest.items() if key[0] in delivery_ids and key[1] == req.get("secondary_metric")]
    outcome_values = [row.get("count") for row in out_rows]
    outcome_confirmed = len(out_rows) == len(deliveries) and all(
        value is not None and (row.get("settles_on") in (None, "") or date.fromisoformat(str(row["settles_on"])) <= cutoff)
        for row, value in zip(out_rows, outcome_values)
    )
    outcome_count = sum(int(value) for value in outcome_values if value is not None)
    secondary_confirmed = len(sec_rows) == len(deliveries) and bool(sec_rows) and all(
        row.get("numerator") is not None and row.get("denominator") not in (None, 0)
        and (row.get("settles_on") in (None, "") or date.fromisoformat(str(row["settles_on"])) <= cutoff) for row in sec_rows
    )
    windows = {row.get("window_days") for row in sec_rows}
    if len(windows) > 1:
        secondary_confirmed = False
    numerator = sum(int(row.get("numerator") or 0) for row in sec_rows if row.get("numerator") is not None)
    denominator = sum(int(row.get("denominator") or 0) for row in sec_rows if row.get("denominator") is not None)
    secondary_pct = Decimal(100) * Decimal(numerator) / Decimal(denominator) if secondary_confirmed and denominator > 0 else None
    objective = req.get("objective")
    if objective == "cost_per_outcome":
        primary = spent / Decimal(outcome_count) if outcome_confirmed and outcome_count > 0 else None
    elif objective == "max_confirmed_outcomes":
        primary = Decimal(outcome_count) if outcome_confirmed else None
    else:
        unit = request_unit_values(req).get(ad_id, decimal_value(req.get("outcome_value_usd")))
        incentive = decimal_value(req.get("incentive_cost_usd")) or ZERO
        prompt = str(req.get("question") or "").casefold()
        subtract_incentive = "subtract the per-order incentive" in prompt or "subtract the per-order" in prompt
        primary = (Decimal(outcome_count) * (unit - (incentive if subtract_incentive else ZERO)) - spent) if outcome_confirmed and unit is not None else None
    return {
        "delivery_ids": sorted(str(did) for did in delivery_ids),
        "spend": spent,
        "outcome_count": outcome_count if outcome_confirmed else None,
        "outcome_confirmed": outcome_confirmed,
        "primary": primary,
        "secondary_pct": secondary_pct,
        "secondary_confirmed": secondary_confirmed,
        "secondary_numerator": numerator if secondary_confirmed else None,
        "secondary_denominator": denominator if secondary_confirmed else None,
        "secondary_windows": sorted(w for w in windows if w is not None),
    }


def _active_ad_limit(bundle: dict[str, Any], ad_id: str, scope_id: str) -> dict[str, Any] | None:
    cutoff = date.fromisoformat(str(bundle["as_of"]))
    rows = []
    for row in bundle.get("ad_limits", []):
        if row.get("ad_id") != ad_id or row.get("scope_id") != scope_id:
            continue
        try:
            report = date.fromisoformat(str(row.get("reported_on")))
            effective = date.fromisoformat(str(row.get("effective_on")))
        except (ValueError, TypeError):
            continue
        if report <= cutoff and effective <= cutoff:
            rows.append(row)
    return max(rows, key=lambda x: (str(x.get("effective_on")), str(x.get("reported_on")))) if rows else None


def validate_plan(bundle: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """Return a structured verdict after independently checking schema, math, and evidence."""
    checks: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    checks.append(_check("official_columns", isinstance(plan, dict) and tuple(plan.keys()) == OUTPUT_COLUMNS, "error", "Plan keys must match the official eight output columns in order."))
    if tuple(plan.keys()) != OUTPUT_COLUMNS:
        errors.append("Plan does not match the official output columns.")
    case_id = str(bundle.get("case_id"))
    checks.append(_check("case_id", str(plan.get("case_id")) == case_id, "error", "Plan case_id must match the bundle."))
    if str(plan.get("case_id")) != case_id:
        errors.append("case_id mismatch.")
    array_keys = ("allocations_json", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json")
    for key in array_keys:
        valid = isinstance(plan.get(key), list) and all(isinstance(item, dict) for item in plan.get(key, []))
        checks.append(_check(f"{key}_shape", valid, "error", f"{key} must be an array of objects."))
        if not valid:
            errors.append(f"{key} is not an array of objects.")
    if not isinstance(plan, dict):
        return {"case_id": case_id, "verdict": "fail", "checks": checks, "errors": errors, "warnings": warnings, "recommended_corrections": []}

    request = bundle["request"]
    budget = decimal_value(request.get("budget_usd")) or ZERO
    allocated = ZERO
    allocations = plan.get("allocations_json") if isinstance(plan.get("allocations_json"), list) else []
    duplicate_pairs: set[tuple[str, str]] = set()
    pairs: dict[tuple[str, str], Decimal] = {}
    scopes = {str(s.get("scope_id")): s for s in bundle.get("scopes", []) if s.get("evidence_role") == "case_scope"}
    ads = {str(a.get("ad_id")): a for a in bundle.get("ads", []) if a.get("evidence_role") != "comparison_arm"}
    source_ids = {str(ref.get("source_id")) for ref in bundle.get("evidence_refs", [])}
    scope_totals: dict[str, Decimal] = {}
    pair_source: dict[tuple[str, str], dict[str, Any]] = {}
    for i, item in enumerate(allocations):
        try:
            ad_id = str(item["ad_variant_id"])
            scope_id = str(item["scope"]["scope_id"])
            amount = decimal_value(item["allocation_usd"])
        except (KeyError, TypeError):
            errors.append(f"Allocation {i} is missing ad_variant_id, scope_id, or allocation_usd.")
            continue
        if amount is None or amount < ZERO:
            errors.append(f"Allocation {i} has invalid or negative spend.")
            continue
        if amount.quantize(CENT) != amount:
            errors.append(f"Allocation {i} is not rounded to cents.")
        allocated += amount
        key = (ad_id, scope_id)
        duplicate_pairs.add(key) if key in pairs else None
        pairs[key] = pairs.get(key, ZERO) + amount
        scope_totals[scope_id] = scope_totals.get(scope_id, ZERO) + amount
        pair_source[key] = item
        scope = scopes.get(scope_id)
        ad = ads.get(ad_id)
        if scope is None or scope.get("eligible") != 1:
            errors.append(f"Allocation {i} uses an absent, context-only, or ineligible scope.")
        if ad is None or ad.get("ad_source") != "campaign" or ad.get("campaign_id") != request.get("campaign_id"):
            errors.append(f"Allocation {i} uses a peer, absent, or different-campaign ad.")
        recomputed = _recompute(bundle, ad_id, scope_id)
        if not recomputed["delivery_ids"]:
            errors.append(f"Allocation {i} has no cutoff-visible historical delivery evidence.")
        if not recomputed["outcome_confirmed"] or recomputed["outcome_count"] in (None, 0):
            errors.append(f"Allocation {i} lacks settled qualifying outcomes.")
        if not recomputed["secondary_confirmed"]:
            errors.append(f"Allocation {i} has pending, missing, partial, or incomparable secondary evidence.")
        else:
            metric = recomputed["secondary_pct"]
            limit = decimal_value(request.get("secondary_limit_pct"))
            operator = request.get("secondary_operator")
            passes = metric is not None and limit is not None and ((operator == "<=" and metric <= limit) or (operator == ">=" and metric >= limit))
            if not passes:
                errors.append(f"Allocation {i} violates the requested secondary limit.")

        for delivery_id in recomputed["delivery_ids"]:
            if delivery_id not in source_ids:
                errors.append(f"Allocation {i} uses delivery evidence not cited in the bundle: {delivery_id}.")

    arithmetic_ok = False
    residual = decimal_value(plan.get("unallocated_budget_usd"))
    if residual is not None:
        arithmetic_ok = residual >= ZERO and (allocated + residual).quantize(CENT) == budget.quantize(CENT)
    checks.append(_check("budget_reconciliation", arithmetic_ok, "error", f"Allocated {public_number(allocated)} + unallocated {public_number(residual)} must equal budget {public_number(budget)}."))
    if not arithmetic_ok:
        errors.append("Budget is not conserved or the residual is invalid.")
    checks.append(_check("nonnegative_allocations", all((decimal_value(a.get("allocation_usd")) or ZERO) >= ZERO for a in allocations if isinstance(a, dict)), "error", "Every allocation must be nonnegative."))
    if duplicate_pairs:
        errors.append("The plan contains duplicate ad/scope allocation pairs.")
        checks.append(_check("unique_pairs", False, "error", "Combine duplicate ad/scope allocations into one record."))
    else:
        checks.append(_check("unique_pairs", True, "error", "Ad/scope allocation pairs are unique."))
    if allocated > budget:
        errors.append("Total rollout allocation exceeds the request budget.")

    for scope_id, amount in scope_totals.items():
        scope = scopes.get(scope_id, {})
        cap = decimal_value(scope.get("max_spend_usd"))
        if cap is not None and amount > cap:
            errors.append(f"Scope {scope_id} exceeds its spend cap.")
    for (ad_id, scope_id), amount in pairs.items():
        limit = _active_ad_limit(bundle, ad_id, scope_id)
        cap = decimal_value(limit.get("max_spend_usd")) if limit else None
        if cap is not None and amount > cap:
            errors.append(f"Ad/scope {ad_id}/{scope_id} exceeds its active ad limit.")
        capacity = limit.get("remaining_capacity") if limit else None
        if capacity is not None:
            metric = _recompute(bundle, ad_id, scope_id)
            hist_spend = metric["spend"]
            hist_outcomes = metric["outcome_count"]
            if int(capacity) <= 0:
                errors.append(f"Ad/scope {ad_id}/{scope_id} has zero remaining fulfillment capacity.")
            elif hist_spend > ZERO and hist_outcomes and amount > hist_spend * Decimal(int(capacity)) / Decimal(hist_outcomes):
                warnings.append(f"Ad/scope {ad_id}/{scope_id} capacity-spend bound is an estimate from historical cost per outcome.")

    evidence_refs = plan.get("evidence_refs_json") if isinstance(plan.get("evidence_refs_json"), list) else []
    cited_ids = {str(ref.get("source_id")) for ref in evidence_refs if isinstance(ref, dict) and ref.get("source_id") is not None}
    nonexistent = sorted(cited_ids - source_ids)
    if nonexistent:
        errors.append("Evidence references contain IDs absent from the case bundle: " + ", ".join(nonexistent))
    checks.append(_check("evidence_ids_exist", not nonexistent, "error", "Every cited source_id must exist in the cutoff-filtered bundle."))
    for row in bundle.get("deliveries", []):
        if row.get("evidence_role") == "case_scope" and row.get("scope_id") in scope_totals:
            try:
                if date.fromisoformat(str(row.get("delivery_date"))) > date.fromisoformat(str(bundle["as_of"])):
                    errors.append("A future delivery is included in allocated evidence.")
            except (TypeError, ValueError):
                errors.append("A cited delivery has an invalid date.")

    expected_header_ok = set(plan.keys()) == set(OUTPUT_COLUMNS)
    if not expected_header_ok:
        warnings.append("Plan field ordering or set differs from the output contract.")
    metric_checks: list[dict[str, Any]] = []
    metrics_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for metric in plan.get("decision_metrics_json", []) if isinstance(plan.get("decision_metrics_json"), list) else []:
        try:
            pair = (str(metric["ad_variant_id"]), str(metric["scope"]["scope_id"]))
            metrics_by_pair.setdefault(pair, []).append(metric)
        except (KeyError, TypeError):
            errors.append("A decision metric is missing its ad/scope identity.")
    for (ad_id, scope_id), allocation in pairs.items():
        recomputed = _recompute(bundle, ad_id, scope_id)
        attached = metrics_by_pair.get((ad_id, scope_id), [])
        if not attached:
            errors.append(f"Allocated {ad_id}/{scope_id} has no supporting decision metric.")
            continue
        metric = attached[0]
        primary = metric.get("primary", {})
        secondary = metric.get("secondary", {})
        objective = request.get("objective")
        primary_expected = recomputed["primary"]
        if objective == "net_value" and primary.get("status") == "projected":
            prompt = str(request.get("question") or "").casefold()
            if "project whole qualifying outcomes" not in prompt or recomputed["outcome_count"] is None or recomputed["spend"] <= ZERO:
                primary_expected = None
            else:
                reservation = decimal_value(primary.get("reservation_usd"))
                predicted = int((reservation * Decimal(recomputed["outcome_count"]) / recomputed["spend"]).to_integral_value(rounding=ROUND_DOWN)) if reservation is not None else -1
                value = request_unit_values(request).get(ad_id, decimal_value(request.get("outcome_value_usd")))
                incentive = decimal_value(request.get("incentive_cost_usd")) or ZERO
                primary_expected = Decimal(predicted) * (value - incentive) - reservation if value is not None and reservation is not None else None
                if primary.get("projected_qualifying_outcomes") != predicted:
                    errors.append(f"Projected qualifying outcomes do not recompute for {ad_id}/{scope_id}.")
        supplied_primary = decimal_value(primary.get("value"))
        primary_ok = primary.get("name") == objective and primary_expected is not None and supplied_primary == primary_expected.quantize(CENT)
        if objective == "max_confirmed_outcomes" and primary_expected is not None:
            primary_ok = primary.get("name") == objective and supplied_primary == primary_expected
        if objective == "net_value" and primary.get("status") == "projected":
            primary_ok = primary.get("name") == objective and primary_expected is not None and supplied_primary == primary_expected.quantize(CENT)
        metric_checks.append(_check(f"primary_metric_{ad_id}_{scope_id}", primary_ok, "error", f"Primary metric independently recomputed from cutoff evidence: {public_number(primary_expected)}.", recomputed["delivery_ids"]))
        if not primary_ok:
            errors.append(f"Primary metric mismatch for {ad_id}/{scope_id}.")
        sec_expected = recomputed["secondary_pct"]
        sec_supplied = decimal_value(secondary.get("value"))
        sec_ok = recomputed["secondary_confirmed"] and sec_expected is not None and sec_supplied == sec_expected.quantize(CENT)
        if not sec_ok:
            errors.append(f"Secondary metric does not recompute for {ad_id}/{scope_id}.")
        metric_checks.append(_check(f"secondary_metric_{ad_id}_{scope_id}", sec_ok, "error", f"Secondary rate independently recomputed: {public_number(sec_expected)}%.", recomputed["delivery_ids"]))
    checks.extend(metric_checks)
    if errors:
        verdict = "fail"
    elif warnings:
        verdict = "review"
    else:
        verdict = "pass"
    return {
        "case_id": case_id,
        "verdict": verdict,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "recommended_corrections": sorted(set(errors)),
    }

"""Small synthetic case bundle shared by backend tests."""


def make_bundle(*, objective="cost_per_outcome", count=4, secondary_num=1, secondary_den=20):
    request = {
        "case_id": "case_test", "campaign_id": "campaign_01", "budget_usd": "100.00",
        "objective": objective, "success_event": "order", "secondary_metric": "defect_rate",
        "secondary_operator": "<=", "secondary_limit_pct": "10", "question": "Optimize campaign.",
        "outcome_value_usd": "25" if objective == "net_value" else None,
    }
    return {
        "case_id": "case_test", "as_of": "2026-01-10", "request": request,
        "scopes": [{"scope_id": "scope_1", "eligible": 1, "max_spend_usd": "50", "evidence_role": "case_scope"}],
        "ads": [{"ad_id": "ad_01", "campaign_id": "campaign_01", "ad_source": "campaign", "evidence_role": "campaign"}],
        "deliveries": [{"delivery_id": "delivery_1", "scope_id": "scope_1", "ad_id": "ad_01", "delivery_date": "2026-01-02", "spend_usd": "20", "evidence_role": "case_scope"}],
        "outcomes": [{"report_id": "outcome_report_1", "delivery_id": "delivery_1", "event": "order", "stage": "outcome", "count": count, "reported_on": "2026-01-05", "settles_on": "2026-01-06", "is_latest": True, "status": "confirmed" if count is not None else "pending"}],
        "secondary_metrics": [{"report_id": "secondary_report_1", "delivery_id": "delivery_1", "metric": "defect_rate", "window_days": 7, "numerator": secondary_num, "denominator": secondary_den, "reported_on": "2026-01-05", "settles_on": "2026-01-06", "is_latest": True, "status": "confirmed"}],
        "ad_limits": [{"limit_id": "limit_1", "ad_id": "ad_01", "scope_id": "scope_1", "reported_on": "2026-01-01", "effective_on": "2026-01-01", "max_spend_usd": "30", "remaining_capacity": None}],
        "evidence_refs": [{"source_id": source, "source_type": "synthetic", "detail": source} for source in ("case_test", "campaign_01", "delivery_1", "outcome_report_1", "secondary_report_1")],
        "data_quality": {"warnings": []},
    }

"""The official Orchestrate allocation-row contract."""

from typing import Any

OUTPUT_COLUMNS = (
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
)


def empty_output_row(case_id: str, budget_usd: float | int) -> dict[str, Any]:
    """Return a schema-correct no-allocation plan with the full budget unspent."""
    return {
        "case_id": str(case_id),
        "allocations_json": [],
        "unallocated_budget_usd": budget_usd,
        "decision_metrics_json": [],
        "creative_recommendations_json": [],
        "comparisons_json": [],
        "evidence_refs_json": [],
        "rationale": "Numerical development baseline: no spend is supported by verified candidate evidence.",
    }

"""Isolated serializer for the conflicting live Orchestrate overview schema.

The checked-out/upstream challenge documents remain the active contract. This
adapter is not used by the runner until the challenge owner resolves the source
conflict.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from contracts.output import OUTPUT_COLUMNS


MCP_OVERVIEW_COLUMNS = (
    "case_id",
    "allocation_plan_json",
    "unallocated_budget_usd",
    "metrics_json",
    "creative_changes_json",
    "comparison_json",
    "evidence_refs_json",
    "rationale",
)

_EXPORT_NAMES = {
    "case_id": "case_id",
    "allocations_json": "allocation_plan_json",
    "unallocated_budget_usd": "unallocated_budget_usd",
    "decision_metrics_json": "metrics_json",
    "creative_recommendations_json": "creative_changes_json",
    "comparisons_json": "comparison_json",
    "evidence_refs_json": "evidence_refs_json",
    "rationale": "rationale",
}


def adapt_row_for_mcp_overview(row: Mapping[str, Any]) -> dict[str, Any]:
    """Rename columns for the MCP overview without altering JSON cell values."""
    if tuple(row.keys()) != OUTPUT_COLUMNS:
        raise ValueError("Input row must use the exact checked-out challenge output contract and field order.")
    return {_EXPORT_NAMES[column]: row[column] for column in OUTPUT_COLUMNS}

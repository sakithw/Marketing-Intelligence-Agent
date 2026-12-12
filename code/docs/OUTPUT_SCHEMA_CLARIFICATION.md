# Output schema decision and clarification request

## Challenge identity and live instructions

- Contest: `hackerrank-orchestrate-december26` (ID `405563`).
- Challenge: `are-the-campaigns-working` (ID `621558`).
- The authenticated submission context identifies the required CSV slot as `output-csv`, accepts `.csv` up to 50 MiB, and directs participants to the challenge's documented output header. No files have been uploaded.
- The authenticated read-only submission validator reports saved upload completeness and warnings; it does not validate a local file or expose an evaluator schema.

## Explicit starter contract

The checked-out and current upstream `problem_statement.md`, `dataset/output.csv`, `dataset/sample_output.csv`, and `dataset/output_json.md` agree on these eight columns, in this order:

```text
case_id, allocations_json, unallocated_budget_usd, decision_metrics_json,
creative_recommendations_json, comparisons_json, evidence_refs_json, rationale
```

The explicit JSON guide describes the value shapes as:

| Column | Value shape |
|---|---|
| `case_id` | String scored request ID. |
| `allocations_json` | Array of objects with `ad_variant_id`, `scope: {scope_id}`, and numeric `allocation_usd`. |
| `unallocated_budget_usd` | Numeric remaining rollout budget. |
| `decision_metrics_json` | Array with `ad_variant_id`, `scope`, and `primary` / `secondary` metric objects. Each metric reports `name`, `value` (or JSON `null`), `unit`, and `status`; the secondary metric also reports `operator`, `limit`, and `meets_limit`. |
| `creative_recommendations_json` | Array describing `ad_variant_id` (or `null` for a new concept), `element`, `proposed_change`, and optional `reference`; supporting source IDs belong in `evidence_refs_json`. |
| `comparisons_json` | Array of completed (`status: analyzed`) or proposed (`status: proposed`) comparisons. Both use `arms`, `varied`, and `held_fixed`; completed rows include `comparison_id` and `finding`, while proposed rows use a `null` ID and `decision_rule`. Include feasibility fields when costs or a result deadline are specified. |
| `evidence_refs_json` | Array of `{source_id, detail}` objects. |
| `rationale` | Brief string explaining the decision against the objective, budget, and secondary limit. |

Every `_json` cell is an array of objects, with `[]` when empty. The guide distinguishes pending/unavailable `null` values from measured zero.

## Overview tuple seen in the earlier live context

A prior live MCP overview response listed this different tuple:

```text
case_id, allocation_plan_json, unallocated_budget_usd, metrics_json,
creative_changes_json, comparison_json, evidence_refs_json, rationale
```

The current authenticated submission instructions refer to the documented problem-statement header. The overview tuple has no nested JSON examples or value-shape definitions in the retrieved context. Treating the names as aliases does not prove evaluator compatibility. `code/contracts/mcp_overview_export.py` remains an isolated, value-preserving mapping for investigation only; production serialization continues to use the explicit starter contract.

## Source history and limits

The locally retained `upstream/main` history shows these contract-related commits: `00f7d55` and `cbd04e9` added the output template; `711dc60` added its JSON field guide; `7e42f30` revised the problem statement; later commits `4e5ecd4`, `bfc1f1d`, `7ba3dad`, `69511e8`, and `04f84a3` updated challenge/dataset material. The local tracking ref's latest listed commit is `04f84a3` (`chore: update dataset`, 2026-12-12 11:47 +05:30). A fresh `git ls-remote upstream refs/heads/main` could not connect to GitHub from this environment, so that local history cannot establish the current remote tip. Public raw `main` copies were independently read and still show the explicit starter tuple.

No read-only schema validator for a local CSV is available. The live validator only reports already-saved uploads. Therefore the implemented contract is selected from the explicit official template and guide, but actual evaluator acceptance remains unverified.

## Clarification for official support (prepared, not sent)

> For contest `hackerrank-orchestrate-december26` (ID 405563), challenge `are-the-campaigns-working` (ID 621558), please confirm the required `output.csv` header and JSON value shapes. The published `problem_statement.md`, `dataset/output.csv`, `dataset/sample_output.csv`, and `dataset/output_json.md` specify `case_id, allocations_json, unallocated_budget_usd, decision_metrics_json, creative_recommendations_json, comparisons_json, evidence_refs_json, rationale`. An earlier MCP overview listed `case_id, allocation_plan_json, unallocated_budget_usd, metrics_json, creative_changes_json, comparison_json, evidence_refs_json, rationale`. Which schema does the evaluator accept, and is there an authoritative schema revision or pre-upload validator for local CSV files?

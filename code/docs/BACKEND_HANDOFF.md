# Backend handoff (Round 02)

This module is a deterministic, numerical-only development baseline. The final agent should call these public interfaces and may add grounded reasoning, comparisons, media interpretation, and test proposals around their results.

## Public contracts

- `backend.repository.build_case_bundle(case_id, dataset_dir="dataset")` returns a JSON-compatible object with the request, brief, cutoff-visible scope/ad/delivery/report/limit/comparison/video records, source references, and data-quality metadata. SQLite opens with `mode=ro` and `PRAGMA query_only=ON`. An in-memory snapshot cache avoids reopening the eight source DBs for each case.
- `backend.metrics.candidate_metrics(bundle)` produces weighted historical metrics by eligible/ineligible case scope and client campaign ad. Each primary and secondary metric includes a status and supporting IDs. Missing evidence remains null; measured zero remains zero.
- `optimization.optimizer.plan_budget(bundle)` returns a dictionary in the exact eight-column output contract. JSON columns remain Python lists/dicts until CSV serialization. Ranking and tie-breaking are deterministic.
- `optimization.optimizer.rank_feasible_candidates(bundle)` exposes the ranked feasible placements to an agent.
- `evaluation.numerical.validate_plan(bundle, plan)` independently recomputes spend, latest reports, outcomes, objective metrics, secondary rates, budget reconciliation, eligibility, limits, cutoffs, and evidence references. It returns `pass`, `review`, or `fail` plus structured checks, errors, warnings, and corrections.

Run from the repository root:

```powershell
python -B -m unittest discover -s code\tests\backend -v
python -B code\main.py --samples
python -B code\main.py --check-all
python -B code\main.py --case-id <scored-case-id>
```

`--samples` checks the 37 worked sample requests and compares placements and reported metrics to `sample_output.csv`; it does not use those reference answers as production inputs. `--check-all` plans and validates all scored cases without writing output. CSV generation is explicitly gated behind `--write-baseline --output <path>` and refuses both the kickoff template and root `output.csv`.

## Calculations and constraints

- Cost per qualifying outcome is total cutoff-visible spend divided by the sum of settled counts for the request's `success_event`; zero outcomes are unavailable for CPO ranking.
- Maximum confirmed outcomes sums the settled counts for the same qualifying event.
- Net value is only calculated where a request supplies a unit value or unambiguous per-ad signed value. Spend is subtracted; incentive is subtracted only when the request explicitly says to subtract it. Original instructions and an interpretation-needed flag are retained otherwise.
- Secondary rates aggregate numerators and denominators before division, so records are weighted by their actual denominator. Zero/missing denominators and mixed windows are unavailable. Both `<=` and `>=` bounds are supported.
- Reports are selected by stable entity keys and latest `reported_on <= as_of`; unsettled or incomplete reports do not become measured zero. Deliveries after `as_of` are excluded.
- Only the client's campaign ads in eligible case scopes can receive budget. Scope and active ad/scope spend caps are enforced; remaining budget is conserved and unsupported amounts remain unallocated.
- Fulfillment capacity is expressed in outcome units, while the output allocates dollars. The baseline converts remaining units to an estimated spend cap using that placement's historical spend per qualifying outcome. This is a conservative modeling bridge, not an official dollar cap; the evaluator flags estimates when relevant.
- The initial allocator is a deterministic ranked greedy policy, not a global nonlinear optimizer. Shared scope caps are enforced while allocating. It does not claim causal lift from historical rates.

## Known limits for integration

- Net-value language that does not provide a structured or unambiguous unit value is surfaced for agent interpretation and is excluded from automatic spend selection.
- Capacity-to-spend conversion assumes historical cost per outcome is a useful planning proxy. The reasoning layer should state uncertainty and consider a small test when requested.
- Request deadlines and proposed test cost feasibility are not yet enforced by the numerical allocator. The reasoning/evaluation layer should check deadlines, test allowance, and test timing before recommending tests.
- Creative eligibility beyond catalog/campaign metadata, platform policy, causal comparison quality, uncertainty intervals, and multimodal media judgments belong to the parallel reasoning and creative work.
- Database schemas contain no declared foreign keys; the repository checks join integrity and reports orphan warnings without mutating source files.
- Only the Python standard library is required. The current environment is Python 3.14; no third-party optimizer or model API is needed for this baseline.

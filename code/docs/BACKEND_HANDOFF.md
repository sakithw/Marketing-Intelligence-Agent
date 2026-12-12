# Backend handoff (Round 02)

This module is a deterministic, numerical-only development baseline. The final agent should call these public interfaces and may add grounded reasoning, comparisons, media interpretation, and test proposals around their results.

## Public contracts

- `backend.repository.build_case_bundle(case_id, dataset_dir="dataset")` returns a JSON-compatible object with the request, brief, cutoff-visible scope/ad/delivery/report/limit/comparison/video records, source references, and data-quality metadata. SQLite opens with `mode=ro` and `PRAGMA query_only=ON`. An in-memory snapshot cache avoids reopening the eight source DBs for each case.
- `backend.metrics.candidate_metrics(bundle)` produces weighted historical metrics by eligible/ineligible case scope and client campaign ad. Each primary and secondary metric includes a status and supporting IDs. Missing evidence remains null; measured zero remains zero.
- `backend.analysis.calculate_comparison_metrics(bundle, comparison_id)` calculates cutoff-filtered arm-level metrics and source IDs; `build_case_bundle` adds all results at `comparison_results`. Assignment and audit rows stay intact in `ab_tests`.
- `backend.analysis.estimate_experiment_feasibility(bundle, rollout_plan)` estimates test cost, residual/test budget, dates, duration, and reporting delay only from explicit inputs. Missing inputs remain null. `backend.eligibility.evaluate_creative_eligibility(bundle, ad_id, scope_id)` checks client ad/scope eligibility and reports language/media unknowns for review.
- `optimization.optimizer.plan_budget(bundle)` returns a dictionary in the exact eight-column output contract. JSON columns remain Python lists/dicts until CSV serialization. Ranking and tie-breaking are deterministic.
- `optimization.optimizer.rank_feasible_candidates(bundle)` exposes the ranked feasible placements to an agent.
- `evaluation.numerical.validate_plan(bundle, plan)` independently recomputes spend, latest reports, outcomes, objective metrics, secondary rates, budget reconciliation, eligibility, limits, cutoffs, and evidence references. It returns `pass`, `review`, or `fail` plus structured checks, errors, warnings, and corrections.
- `evaluation.numerical.normalize_plan(bundle, proposal, baseline_plan=None)` completes a plan from a trusted baseline when needed, rounds allocations down to cents, rebuilds residual budget, attaches support references, and returns `accepted`, findings, and a complete normalized plan only after independent validation.
- `evaluation.pipeline.run_agent_case(bundle, model_client)` runs the numerical plan, AI enrichment and both evaluators. A missing client, failed model call, or failed semantic review is never marked as a successful AI result.
- `evaluation.batch.run_agent_batch(...)` supports selected/full case ID batches, stable output ordering, model-client concurrency, per-case timeout reporting, atomic checkpoints, cross-process locking, and checkpoints fingerprinted from source data, code, prompts and nonsecret model configuration. Retrying a noncomplete case is supported by resuming the same checkpoint.
- `backend.runtime.GuardedModelClient` adds an optional request-rate limit and conservative USD cost cap; a cap requires explicit model prices and blocks calls when a safe estimate is unavailable.

Run from the repository root:

```powershell
python -B -m unittest discover -s code\tests\backend -v
python -B code\main.py --samples
python -B code\main.py --check-all
python -B code\main.py --case-id <scored-case-id>
python -B code\main.py --mock-agent-case-id <case-id>
python -B code\main.py --agent-case-id <case-id>
python -B code\main.py --agent-cases case_01,case_02 --output .\dev-agent.csv --checkpoint .\local\agent-checkpoint.json
python -B code\tests\run_all.py
```

`--samples` checks the 37 worked sample requests and compares placements and reported metrics to `sample_output.csv`; it does not use those reference answers as production inputs. `--check-all` plans and validates all scored cases without writing output. CSV generation is explicitly gated behind `--write-baseline --output <path>` and refuses both the kickoff template and root `output.csv`.

The agent CLI never writes root `output.csv` during development. `--agent-case-id` uses runtime environment settings from `AI_SUBSYSTEM_IMPLEMENTATION.md`; `--mock-agent-case-id` is an offline test only and is not evidence of a real model call. `--agent-cases` and `--agent-all` require an output path, checkpoint fingerprint, configured model and secret variable. Optional `--max-run-cost-usd` requires a model price table; `--rate-limit-rps`, `--workers`, `--case-timeout`, and `--checkpoint` bound batch behavior.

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
- Test feasibility uses explicitly stated cost/date/duration data only. If exact start date, duration, reporting delay, test allowance, or client-specific restrictions are absent, the service returns unknowns; a reviewer/agent must not turn them into a confident yes.
- The batch timeout is recorded per case, but Python threads cannot be forcibly terminated; provider call timeouts and retries are the effective hard boundary. The run waits for outstanding workers before process shutdown.
- Creative language mismatch or missing language labels are surfaced as review findings; language detection is not inferred. Platform policy, semantic creative interpretation, causal validity, and uncertainty intervals remain reasoning/evaluation responsibilities.
- Live Orchestrate MCP reported an output-column tuple that differs from this checkout's `problem_statement.md` and `dataset/output.csv`. Resolve this official-contract mismatch before final output generation; the current implementation preserves the checkout's starter contract.
- No authorized runtime model is configured in this environment. Mock integration tests verify wiring only, not live provider behavior or campaign reasoning quality.
- Database schemas contain no declared foreign keys; the repository checks join integrity and reports orphan warnings without mutating source files.
- Core backend, optimization, orchestration, and evaluator use Python 3.14 standard library. Optional Pillow 13.0.0 is installed only in the isolated `.venv` from `requirements-media.txt` and its image resize path is tested. The system interpreter has no Pillow; ffmpeg/ffprobe remain unavailable, so local video extraction reports unavailable. No third-party optimizer is used.

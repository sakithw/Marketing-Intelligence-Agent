# Round 03 system integration handoff

## Integrated call path

1. `build_case_bundle` provides source-preserving, cutoff-filtered evidence and adds deterministic `comparison_results` keyed by comparison then arm. Each arm contains delivery IDs, primary/secondary calculations, statuses, reporting cutoff and source IDs. Raw comparison assignment/audit records remain in `ab_tests`.
2. `plan_budget` supplies the stable numerical baseline and candidate metrics. It remains deterministic and peer-safe.
3. `estimate_experiment_feasibility(bundle, rollout_plan)` exposes only explicitly supplied arm prices, fees, test budget, dates, duration and reporting delay. Missing values stay null; eligibility scopes are listed while unstructured client restrictions remain review-only.
4. `evaluate_creative_eligibility` distinguishes hard client/ad/scope failures from unknown or review-only language/media compatibility.
5. `enrich_plan` receives the comparison data, candidate metrics, stable IDs, language-bearing source rows, video segment facts, and feasibility in `data_quality`. Its allocation callback is wired to `normalize_plan`.
6. `run_agent_case` validates the baseline, requires a successful agent call, runs numerical and semantic evaluators, and fails closed on malformed/fallback model behavior. It writes per-case traces to the configured trace directory (OS temp by default).
7. `run_agent_batch` preserves request order, fingerprints source/code/prompt/model settings, uses atomically replaced checkpoint files with cross-process locking, and returns a final plan list only for complete cases. The CLI writes only when every requested case has a complete result.

## Output contract discrepancy requiring resolution

The checked-out `problem_statement.md`, `dataset/output.csv`, sample output, and `contracts.output.OUTPUT_COLUMNS` agree on:

```text
case_id, allocations_json, unallocated_budget_usd, decision_metrics_json,
creative_recommendations_json, comparisons_json, evidence_refs_json, rationale
```

The authenticated live Orchestrate MCP for contest `hackerrank-orchestrate-december26` / challenge `are-the-campaigns-working` returned a different overview contract:

```text
case_id, allocation_plan_json, unallocated_budget_usd, metrics_json,
creative_changes_json, comparison_json, evidence_refs_json, rationale
```

This is an unresolved official source conflict. Current code keeps the local starter contract, which preserves all supplied sample checks. Do not generate final root `output.csv` or upload until the challenge owner/live contract confirms which tuple the evaluator expects.

## Runtime, usage and traces

The model adapter reads only environment configuration. No model endpoint/model/API credential variable was found configured in this session, so no paid or live call was made. `--mock-agent-case-id` is explicitly marked mock and cannot be treated as campaign analysis. The optional cost guard requires an explicit model price table and blocks calls when a safe reservation cannot be computed. Provider usage reports include actual provider token fields when returned; null token/cost fields remain unknown. Mock calls have no actual token or price data.

Per-case agent traces default to the OS temporary directory, can be directed using `MARKETING_AGENT_TRACE_DIR`, and are not checked into Git. Export the completed Codex session and other relevant harness sessions according to `agent_trace_instructions.md` only after finishing work intended for submission.

## Environment limits

- Python 3.14.3 is active; no third-party dependency is required for backend, SQLite, optimizer, model HTTP, evaluator, or batch checkpoint support. An isolated `.venv` has Pillow 13.0.0 via `requirements-media.txt`; the actual resize path passes there. The base interpreter remains dependency-free.
- ffmpeg and ffprobe are absent. Local video probing/frame extraction reports explicit unavailability; timestamped video metadata already supplied in the dataset remains available.
- No dataset file was edited. Language fields are preserved as supplied; missing creative-language labels are review findings, not detected languages.
- Runtime retries are handled by CODEX B's client. The runner supports configured worker concurrency and per-case timeout reporting, but Python cannot forcibly stop a timed-out thread; clients' HTTP timeout is the effective request-level boundary.
- This round does not run the complete live 500-case agent or generate submission artifacts. A mock single-case end-to-end run succeeds, while an unconfigured AI run is explicitly rejected.

## Regression and integration tests

From repository root run:

```powershell
python -B code\tests\run_all.py
python -B code\main.py --samples
python -B code\main.py --check-all
python -B code\main.py --mock-agent-case-id case_01
```

The suite includes backend arithmetic/cutoff cases, integration of both public subsystems, normalizer acceptance/rejection, arm-metric derivation, experiment input uncertainty, malformed model response handling, batch resume/fingerprint behavior, concurrent atomic checkpoint integrity, cost guard behavior, and serialization shape. Sample outputs are read only by the explicit development regression path, never by production planning.

CODEX B Round 03 changes are not yet available as a completed handoff. Once
`C:\Project\Other\Marketing-Agent-B-R03.ready.json` exists, review its test
results and invoke `code\tools\integrate_codex_b_round03.ps1` from PowerShell.
The script requires clean `main` checkouts and the known CODEX B Round 02 base,
checks each listed commit's ancestry and changed paths against B's ownership,
imports only listed commits locally, and reruns the combined regressions. It
never pushes. Stop for human review on conflicts or any failing check.

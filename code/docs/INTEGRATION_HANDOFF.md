# Round 03 system integration handoff

## Integrated call path

1. `build_case_bundle` provides source-preserving, cutoff-filtered evidence and adds deterministic `comparison_results` keyed by comparison then arm. Each arm contains delivery IDs, primary/secondary calculations, statuses, reporting cutoff and source IDs. Raw comparison assignment/audit records remain in `ab_tests`.
2. `plan_budget` supplies the stable numerical baseline and candidate metrics. It remains deterministic and peer-safe.
3. `estimate_experiment_feasibility(bundle, rollout_plan)` exposes only explicitly supplied arm prices, fees, test budget, dates, duration and reporting delay. Missing values stay null; eligibility scopes are listed while unstructured client restrictions remain review-only.
4. `evaluate_creative_eligibility` distinguishes hard client/ad/scope failures from unknown or review-only language/media compatibility.
5. `enrich_plan` receives the comparison data, candidate metrics, stable IDs, language-bearing source rows, video segment facts, and feasibility in `data_quality`. Its allocation callback is wired to `normalize_plan`.
6. `run_agent_case` validates the baseline, requires a successful agent call, runs numerical and semantic evaluators, and fails closed on malformed/fallback model behavior. It writes per-case traces to the configured trace directory (OS temp by default).
7. `run_agent_batch` preserves request order, fingerprints source/code/prompt/model settings, uses atomically replaced checkpoint files with cross-process locking, and returns a final plan list only for complete cases. The CLI writes only when every requested case has a complete result.

`evaluation.pipeline.build_backend_services()` binds the actual candidate metric,
comparison metric and audit, delivered video-window, creative eligibility,
experiment feasibility, and plan-validation functions through
`agent.backend_adapter.BackendServices`. The adapted bundle and service object
are passed into the intelligence workflow. The agent has an explicit
`check_creative_eligibility` tool, and the reasoning evaluator receives the
same case bundle with backend candidate/comparison evidence.

## Output contract discrepancy requiring resolution

The checked-out `problem_statement.md`, `dataset/output.csv`,
`dataset/sample_output.csv`, `dataset/output_json.md`, and
`contracts.output.OUTPUT_COLUMNS` agree on:

```text
case_id, allocations_json, unallocated_budget_usd, decision_metrics_json,
creative_recommendations_json, comparisons_json, evidence_refs_json, rationale
```

The current upstream `main` versions of `problem_statement.md`,
`dataset/output.csv`, `dataset/sample_output.csv`, and `dataset/output_json.md`
also agree on that tuple. The authenticated live Orchestrate MCP resolves the
same challenge identity (contest ID 405563 / slug
`hackerrank-orchestrate-december26`, challenge ID 621558 / slug
`are-the-campaigns-working`) but its challenge overview reports a different
tuple:

```text
case_id, allocation_plan_json, unallocated_budget_usd, metrics_json,
creative_changes_json, comparison_json, evidence_refs_json, rationale
```

The MCP guide pins the challenge documents to revision
`46c4f753194bb8965e5483953f520b1527638ee6`, while current upstream documents
still show the starter tuple. The live submission checklist says to follow the
challenge's documented header; no read-only evaluator-contract validation is
available to resolve the conflicting overview fields. The cause (stale
overview metadata versus a different evaluator contract) cannot be established
from available sources. Keep the starter tuple internally and do not claim the
final format is confirmed. `contracts/mcp_overview_export.py` provides an
isolated value-preserving name mapping for investigation only; the production
writer does not call it. Do not generate final root `output.csv` or upload
until the challenge owner or an authoritative validator confirms the tuple.

## Runtime, usage and traces

The model adapter reads only environment configuration. `python -B code\main.py
--validate-config` checks endpoint, secret-variable presence, model names,
declared capabilities, per-model prices and pricing source/date, timeout,
concurrency, rate, token/retry/repair
limits, and an explicit USD run cap without making a provider request or
printing key values. Exact Windows setup is in `code/README.md`. No runtime
endpoint, model ID, or API key was configured in this session, so no paid or
live call was made. `--mock-agent-case-id` is explicitly marked mock and
cannot be treated as campaign analysis. The optional cost guard requires an
explicit model price table and blocks calls when a safe reservation cannot be
computed. Provider usage reports include actual provider token fields when
returned; null token/cost fields remain unknown. Mock calls have no actual
token or price data.

Per-case agent traces default to the OS temporary directory, can be directed using `MARKETING_AGENT_TRACE_DIR`, and are not checked into Git. Export the completed Codex session and other relevant harness sessions according to `agent_trace_instructions.md` only after finishing work intended for submission.

## Environment limits

- Python 3.14.3 is active; no third-party dependency is required for backend, SQLite, optimizer, model HTTP, evaluator, or batch checkpoint support. An isolated `.venv` has Pillow 13.0.0 via `requirements-media.txt`; the actual resize path passes there. The base interpreter remains dependency-free.
- CODEX B's verified Round 03 media check decoded/encoded 60/60 JPEG assets and resized 5 at 640 px; its Windows GDI+ fallback worked. It parsed metadata for 28/28 MP4 files, but decoded zero frames. No audio analysis was verified.
- ffmpeg and ffprobe are absent. Local video frame extraction reports explicit unavailability; timestamped video metadata already supplied in the dataset remains available.
- No dataset file was edited. Language fields are preserved as supplied; missing creative-language labels are review findings, not detected languages.
- Runtime retries are handled by CODEX B's client. The runner supports configured worker concurrency and per-case timeout reporting, but Python cannot forcibly stop a timed-out thread; clients' HTTP timeout is the effective request-level boundary.
- The CODEX B Round 03 benchmark was mock-only. There are no authorized runtime credentials, no provider comparison, and no live model-quality result from this checkout.
- CODEX B's Round 03 commits `5f52ed0` and `2fb3f3c` were imported locally after marker ancestry/path checks. Round 04 handoff remains pending; wait for it before any final scored live execution.
- Post-import regression currently has three failures; updated service wiring, mock reviewer fixtures, and the outdated arm-metric expectation are being corrected and must pass before any push.
- This round does not run the complete live 500-case agent or generate final submission artifacts. No runtime model is configured and the official schema conflict remains unresolved.

## Regression and integration tests

From repository root run:

```powershell
python -B code\tests\run_all.py
python -B code\main.py --samples
python -B code\main.py --check-all
python -B code\main.py --mock-agent-case-id case_01
```

The suite includes backend arithmetic/cutoff cases, integration of both public subsystems, normalizer acceptance/rejection, arm-metric derivation, experiment input uncertainty, malformed model response handling, batch resume/fingerprint behavior, concurrent atomic checkpoint integrity, cost guard behavior, and serialization shape. Sample outputs are read only by the explicit development regression path, never by production planning.

The CODEX B Round 03 handoff has been imported. Wait for
`C:\Project\Other\Marketing-Agent-B-R04.ready.json` before final live execution.
The Round 03 guarded import script remains as the audit record and is not a
Round 04 importer.

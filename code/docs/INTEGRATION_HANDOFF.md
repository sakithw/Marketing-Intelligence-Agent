# Round 05 production integration handoff

## Current status (2026-12-13)

- CODEX B Round 04 commits `db07ae488236549bfe23f8676e7c7799ee05a278` and
  `d5006574e287acd003c6320f1aa412610e00273f` were checked against the R04
  ready marker, reviewed, and imported locally as `211e90a` and `020cd74`.
  Two overlapping edits were resolved while retaining A's creative
  eligibility service and B's explicit feasibility data. B Round 05 commits
  `8e0393ec330deb5bb849e8cc45396d2b93aef916` and
  `e692712b412a59a9287b441aeeacd2400b1244ec` were verified against the R05
  marker and imported locally as `dd63841` and `5fac2a8`. The conflicts were
  resolved by keeping A's validated repair controls and adding B's rollout
  baseline to deterministic feasibility checks.
- Verified fixes in this round: campaign briefs resolve by their explicit
  campaign ID (0 `brief_mapping` errors in 500 scored requests), and the
  combined evaluator consumes the comparison check names emitted by R04.
- Regression results after R05: 98 tests pass in `.venv` with optional Pillow and the
  available FFmpeg binary; 37/37 sample allocations and 270/270 sample metric
  rows match; 500/500 numerical smoke cases pass.
- A full offline mock batch after R05 processed 500 scored cases and emitted
  500 local traces. Pipeline results were 302 `complete` and 198
  `validation_failed` with reasoning `needs_review`; its development report has
  493 `needs_review` verdicts and 7 passes. The canned mock does not reliably satisfy the
  independent-review schema, and creative eligibility can remain uncertain
  when language or media labels are absent. Safeguards were retained. The mock
  made 0 provider calls (3,479 mock calls; token counts unavailable), and no
  prediction CSV was produced because not every case passed. These results are
  not a live model run or valid submission output.
- Runtime provider settings and authorized spend cap are absent. The final
  live 500-case run, root `output.csv`, final submission reports, and archives
  remain ungenerated. Current free C: space is 14,837,772,288 bytes.
- The explicit starter schema agrees across the checked-out templates and JSON
  guide; the earlier MCP overview tuple still conflicts. No local live
  evaluator validator is available. See
  `OUTPUT_SCHEMA_CLARIFICATION.md`; actual evaluator acceptance is unverified.
- GitHub private visibility could not be verified with available credentials
  and network access, so no push was made. The active Codex trace cannot yet be
  exported as a finished session, and the examined B candidate trace was not
  attributable to B's workspace.

The sections below retain the architecture and contract notes from Round 03;
the historical environment and regression status has been replaced above.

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

## Environment limits (historical Round 03 notes)

- Python 3.14.3 is active; no third-party dependency is required for backend, SQLite, optimizer, model HTTP, evaluator, or batch checkpoint support. An isolated `.venv` has Pillow 13.0.0 via `requirements-media.txt`; the actual resize path passes there. The base interpreter remains dependency-free.
- CODEX B's verified Round 03 media check decoded/encoded 60/60 JPEG assets and resized 5 at 640 px; its Windows GDI+ fallback worked. It parsed metadata for 28/28 MP4 files, but decoded zero frames. No audio analysis was verified.
- A temporary FFmpeg 4.2.2 binary was available for this round's media tests; it decoded the selected frames. The binary is not bundled or treated as a production dependency. Use a maintained, trusted FFmpeg build for production media analysis.
- No dataset file was edited. Language fields are preserved as supplied; missing creative-language labels are review findings, not detected languages.
- Runtime retries are handled by CODEX B's client. The runner supports configured worker concurrency and per-case timeout reporting, but Python cannot forcibly stop a timed-out thread; clients' HTTP timeout is the effective request-level boundary.
- No provider benchmark or live model-quality result exists. No runtime model is configured.
- Round 03 and Round 04 integrations are present locally. Current verified regression results and outstanding Round 05 gates are listed above.

## Regression and integration tests

From repository root run:

```powershell
python -B code\tests\run_all.py
python -B code\main.py --samples
python -B code\main.py --check-all
python -B code\main.py --mock-agent-case-id case_01
```

The suite includes backend arithmetic/cutoff cases, integration of both public subsystems, normalizer acceptance/rejection, arm-metric derivation, experiment input uncertainty, malformed model response handling, batch resume/fingerprint behavior, concurrent atomic checkpoint integrity, cost guard behavior, and serialization shape. Sample outputs are read only by the explicit development regression path, never by production planning.

The Round 04 and Round 05 handoffs have been imported. Re-check ready markers,
ancestry, clean-main state, and exact-path scope for any later handoff; rerun
all regressions after each integration.

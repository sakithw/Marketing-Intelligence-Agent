# Round 06 independent audit and handoff

Audit date: 2026-12-13 (Asia/Colombo). CODEX B reviewed CODEX A's Gemini implementation at commit `d47644b329eae1809b9138ef050626f93fb646f9` read-only. B's intelligence tests ran against the pinned Round 05 A+B integration snapshot. No model API call, prediction generation, upload, submission, or A-worktree edit was made.

## CODEX A Round 07 follow-up

The findings below describe the pinned snapshot available to CODEX B and are historical for that revision. CODEX A integrated B's documentation handoff and tested the current A `main`. All 20 case IDs listed in `ROUND05_QUALITY_AUDIT.md` now resolve `campaign_11` to `campaign_briefs/barnes-and-noble.md`; direct `get_evidence_records` retrieval returned the brief text and its single matching evidence source for all 20, with zero `brief_mapping` errors. The brief-resolution finding is therefore stale against the current A `main`, although it accurately describes the older preserved mock artifact.

CODEX A also added per-provider-attempt request pacing, numeric and HTTP-date `Retry-After` parsing, fail-closed stopping on quota-exhaustion responses or retry delays beyond 60 seconds, a configured daily provider-attempt ceiling, a conservative local input-TPM window based on UTF-8 prompt/tool payload bytes, and fail-closed checks for tool, JSON-mode, and vision capability overrides. The Free Tier assertion and project limits remain external configuration inputs; they do not prove billing state or discover cross-process quota usage. See `ROUND07_READINESS.md` for exact verification and remaining gates.

## Executive status

- B intelligence tests: **58 passed**.
- Combined pinned A numerical, integration, and B intelligence baseline: **97 passed, 1 skipped** (optional Pillow dependency).
- No B-owned generalized code defect was reproduced; no source-code change was justified in this round.
- A's local `.local/round05-mock/summary.json` does **not** match the aggregate figures in the Round 06 task. It reports 500 executions complete and 500 `needs_review`. Its `rejections.json` records 20 `validation_failed` cases, all with an error-severity `brief_mapping` warning and numerical validation `pass`; 19 distinct case IDs, because `case_44` was retried. The mock report under `final-rerun` is explicitly development-only. The `302 complete / 198 validation_failed / 493 needs_review / 7 pass` run was not present among the inspected local artifacts, so its case-level causes cannot be independently classified here.
- The 20 known brief failures are a genuine A backend lookup defect previously documented in Round 05; the fail-closed evidence evaluator is correct. Generic mock responses contain empty evidence, creative, and comparison arrays and generic rationales; `needs_review` from such responses is expected harness behavior and does not measure real model quality.
- No FFmpeg 9.1 archive/executable was available locally to verify or run. Existing FFmpeg 4.2.2 fixture tests remain test-only; they are not production-dependency verification.
- No required HackerRank submission artifact is uploaded. Do not treat this audit as submission-ready.

## Reviewed Gemini implementation (`d47644b`)

### Behaviors verified by code inspection

- The provider client targets Google's documented OpenAI-compatible base `https://generativelanguage.googleapis.com/v1beta/openai` and appends `/chat/completions`; authentication is a Bearer key read from the configured environment variable.
- Free-only defaults pin text, reasoning, and vision to `gemini-3.8-flash`, disable fallback by default, use the `GEMINI_API_KEY` environment-variable name, and require an explicit positive configured rate, zero-priced model entry, and `FREE_TIER_CONFIRMED` assertion before sending a request. Credentials are not printed in this audit.
- Request construction can send `response_format: {type: "json_object"}` and tool definitions when the configured capability map enables them. JSON object parsing rejects non-object JSON. Provider-side function calling, JSON response formats, image input, and the OpenAI-compatible endpoint are documented by Google; this audit did not make a call to verify a particular model/account configuration.
- Retryable HTTP 429 and 5xx responses use bounded retries, numeric `Retry-After` where supplied, otherwise exponential backoff with jitter. Errors are truncated and redact the configured key and common bearer/API-key forms.
- The client records input/output/total/reasoning/unaccounted/reported-delta token fields when returned and marks costs unknown for unexplained token deltas in ordinary priced operation. The outer runtime supplies a request-rate and conservative cost-reservation wrapper.
- Usage report distinguishes calls, attempts, retries, case requests, token fields, per-model totals, and configured budget usage.

### Required A-owned safeguards/fixes

1. **Rate limit every provider attempt.** `GuardedModelClient` paces a logical `complete()` call, but the inner `ModelClient` retries HTTP calls inside that call without another pacing check. A retry can therefore exceed configured requests per second. Move throttling inside the per-attempt loop or inject a shared limiter and verify the configured limit against the project’s RPM/TPM/RPD, not an assumed universal RPS.
2. **Make free-only an operational invariant, not an environment assertion.** `FREE_TIER_CONFIRMED` is a caller assertion; code cannot verify the project’s billing mode or actual remaining quota. More materially, `_parse()` forces estimated cost to `0` whenever `free_only` and configured prices are zero, independent of provider billing state. Require a verified billing-disabled project for this mode, keep paid billing disabled as the external guard, and label zero cost as *configured free-tier estimate* unless it is cross-checked with provider billing/usage. Do not report that a zero in local pricing prevents charges.
3. **Lock or validate required capabilities under free-only.** `capabilities.setdefault()` preserves user-provided false flags. `_enforce_free_only()` does not validate `tools`, `json_mode`, or `vision`; a configuration override can silently omit tool/JSON request fields or undermine image analysis. Reject incompatible capability overrides or pin required flags for the selected task.
4. **Bound total attempts and daily use explicitly.** The retry count is finite, but the configuration has no daily request/token budget and no admission control for the full 500-case workload. Use provider-project quota values and stop before RPD/TPM exhaustion; preserve bounded concurrency and the per-attempt limiter.
5. **Harden retry delay parsing.** Numeric `Retry-After` is handled; HTTP-date form is ignored in favor of local exponential backoff. This is not an unbounded retry, but recognizing both legal forms would better respect provider throttling.
6. **Keep model-specific behavior as a preflight gate.** The OpenAI compatibility docs establish endpoint/API shape, not that every Gemini model supports the exact tool schema, response-format mode, modality payload, quota, or quality required for this submission. Use offline tests now and provider calls only in CODEX A's separately authorized pilot.

Google's current Gemini pricing page lists Gemini 3.8 Flash Standard free-tier text/image/video token pricing as free of charge and gives paid-tier rates separately. This does not prove a particular project is in the free tier or that its account billing is disabled. The same official docs warn that rate limits are project/model-specific and surfaced in AI Studio. See [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing), [Gemini API rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai), [function calling](https://ai.google.dev/gemini-api/docs/openai#function-calling), [structured output](https://ai.google.dev/gemini-api/docs/structured-output), and [image understanding](https://ai.google.dev/gemini-api/docs/vision).

## Mock run and marketing-intelligence audit

### What is supported by preserved evidence

- In the local `round05-mock` artifact, the 20 rejections all fail on `evidence_retrieval`, with `brief_mapping` severity `error`. Numerical checks pass. The upstream brief exists for campaign 11/Barnes & Noble, but the A R04 resolver's punctuation handling did not reconcile ampersand and the word `and`. This is a backend data-resolution defect, not an AI reasoning failure. Keep the evaluator fail-closed until the bundle contains a correct brief.
- The mock returns no usable evidence references, creative recommendations, or comparison references. Semantic review should flag those omissions. A mock-only `needs_review` rate must not be presented as model accuracy or evidence that all reasoning logic is defective.
- 37 worked samples are exercised by `test_all_37_worked_samples_match_actual_bundle_and_plan_shapes`. That verifies real bundle/plan integration and shapes, not that model-generated prose matches worked-answer semantics or that creative claims have been visually validated.
- No standalone audit artifact for the prompt-referenced 302/198 run was found. A should provide its exact report/trace path and run fingerprint before anyone attributes those failures to generic mock output or backend defects.

### Reasoning checks retained

- Translate the client's explicit primary objective into the matching metric and direction; preserve the secondary limit as a hard guardrail. A low primary cost/value metric never excuses breaking the guardrail.
- Use only eligible client creatives and market/audience/channel placements at the request cutoff. Peer ads may inspire a new concept but may not be selected for client spend.
- Treat no report, pending outcome, partial window, and measured zero as distinct states. Keep unavailable metrics as null/unknown and do not turn them into zero.
- Creative statements must match supplied copy, inspected image content, or sampled video frames and cite the ad/asset/source. Sparse video frames support only those sampled moments; no claim about uninspected motion or sound is justified.
- A completed A/B result is causal only when backend evidence supports assignment/exposure, same comparison population and period, settled outcomes, and one isolated planned difference. Compare spend, qualifying outcomes, denominators, guardrail rates, and pending windows. Confounded or incomplete tests remain descriptive/inconclusive.
- A proposed experiment is useful only if it changes a stated client decision, isolates a testable factor, has a deterministic backend quote, fits remaining test budget, and can settle by an explicitly supplied deadline. Unknown price/timing stays unknown; do not invent feasibility.
- Each evidence reference must resolve to a case-bundle source ID visible by `as_of`; the rationale must align with allocations, objective, guardrail and evidence.

## Output contract reconciliation

**Conclusion: use the eight published columns with `allocations_json`.** Current official `problem_statement.md`, `dataset/output.csv`, `dataset/sample_output.csv`, and `dataset/output_json.md` agree on:

`case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`

The official JSON guide defines the nested array shapes and uses `[]` for empty `_json` arrays, with `null` for unavailable values and zero reserved for measured zero. The live authenticated submission requirements identify the `output-csv` slot, accepted `.csv`, 50 MiB limit, and point to `problem_statement.md#required-output`; that metadata does not expose a different column schema or local CSV evaluator. An earlier Orchestrate overview tuple used `allocation_plan_json`, `metrics_json`, `creative_changes_json`, and singular `comparison_json`; that tuple is explicitly isolated in `code/contracts/mcp_overview_export.py` and is not the submission schema. Do not export those aliases absent written evaluator confirmation.

Supporting official sources: [problem statement](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/problem_statement.md#required-output), [JSON field guide](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/dataset/output_json.md), [starter output template](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/dataset/output.csv), and [submission requirements](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/SUBMISSION.md).

## Media and production decoder

Previously verified and preserved in Round 04/05:

- 60 JPEG image assets decoded; 28 MP4 videos decoded; 84 sparse frames extracted.
- The Round 05 integration test used only the local imageio-ffmpeg 0.8.2 Windows fixture, FFmpeg 4.2.2, SHA-256 `67f43fd32c252d35948c5154486145c73c59e95c57e718c54fe650ff7f25fe48`. Served-window enforcement, engagement-linked segment selection, timestamp/PTS output, and JPEG vision payload wiring were checked against that fixture.
- This Round 06 run re-executed the real-frame, window and image-encoding tests; it did not inspect audio.
- No verified rotated-video fixture or semantic-model accuracy result is available. Do not claim audio understanding or full continuous-video understanding.

FFmpeg's official download page points to Gyan.dev and BtbN for Windows builds. Gyan's current page identifies release 9.1 essentials (2026-11-20), provides adjacent `.ver`/`.sha256` sidecars, and recommends 7-Zip for the 7z archive. The release candidate is therefore a reasonable source to verify, but no archive/executable was present in the accessible temp directories in this Round 06 run. The earlier partial 113 MB ZIP attempt failed integrity checks. No checksum could be matched against a local payload and no 9.1 binary was run. Retain the prior verified setup instructions in [Round 05](ROUND05_QUALITY_AUDIT.md#production-video-decoder); do not treat this source-page review as an installed dependency. Source: [FFmpeg download page](https://ffmpeg.org/download.html), [Gyan.dev Windows builds and sidecars](https://www.gyan.dev/ffmpeg/builds/).

## Submission archive and trace audit

The live authenticated Orchestrate submission state is `submission_open`; no artifact is uploaded, no workflow step is complete, and the submission is not complete. Required slots are `code-zip` (`.zip`, 50 MiB), `output-csv` (`.csv`, 50 MiB), and `chat-transcript` (`.zip`, 50 MiB). No upload, validation mutation, or finalization was requested or performed.

Before upload, A must build fresh archives and inspect contents. `code.zip` needs runnable source/configuration/dependency files, its README, `evaluation/evaluation.md` with one actual evaluator verdict/reason per scored case, the full-run actual `evaluation/usage_report.md`, and scored agent traces. It must exclude the input dataset, secrets, `.env`, `.git`, local/cache artifacts, installed environments, nested archives and stale files. The code README's documented command must reproduce output using the kickoff data. `output.csv` must be generated through the solution API and checked for the exact header, all 500 IDs and JSON value validity; do not hand-edit it. `chat_transcript.zip` must contain authentic `log.txt` and `agent-trace.zip` at archive root; `agent-trace.zip` must contain relevant, completed, reviewed Codex rollout exports under the proper harness folder. No local final package or scored output exists in B; no package was built in this audit.

Metadata-only scan found four Codex rollout JSONL candidates dated Dec 13 under `C:\Users\LENOVO\.codex\sessions\2026\12\13`: `rollout-2026-12-13T01-07-17-01a26bc2-7a24-7fa3-bc8b-f1beba1950c7.jsonl`, `rollout-2026-12-13T01-14-08-01a26bc8-c03d-7163-af14-cc4fab18368b.jsonl`, `rollout-2026-12-13T01-14-23-01a26bc8-fce5-7920-bef9-0723cebe7d16.jsonl`, and `rollout-2026-12-13T01-18-26-01a26bcc-afc5-7d60-9d36-74a74a3f2c19.jsonl`. All four record `cwd=C:\Project\Other\hackerrank-orchestrate-december26` (A), not the B checkout. Therefore this audit does **not** claim any as a verified B-worktree rollout. Preserve them under their authentic session metadata; after the current session is closed, A/the participant must choose only sessions that actually belong to the challenge work, stage completed raw exports under `agent-trace/codex/`, inspect the staged copies for credentials/private data, and follow `agent_trace_instructions.md`. Do not rename or relabel these A-cwd traces as B traces.

## Tests and credentials check

- B suite command: `python -B -m unittest discover -s code\tests\intelligence -p 'test_*.py' -v` with `PYTHONPATH` including B `code` and the pinned R05 A+B overlay, `MARKETING_AGENT_TEST_BACKEND_ROOT` set to that overlay, and `MARKETING_AGENT_FFMPEG` set to the old test fixture: **58 tests passed**.
- Combined pinned baseline command: `python -B code\tests\run_all.py` from the isolated R05 snapshot with B `code` first on `PYTHONPATH`: **97 tests passed, 1 skipped**. The skipped case is optional Pillow resizing.
- `Get-ChildItem Env:` search for model/API credential variable names yielded no matches; no values were read or recorded. No network model call was made.
- No new test/code correction was needed. Tests are offline wiring, integration, schema, adversarial evaluator and numeric regression checks, not live model benchmarks.

## Required handoff to CODEX A

1. Provide the exact source path, report, and run fingerprint for the prompt-referenced 302/198 mock run; reconcile its counts against the preserved 500-complete/500-review Round 05 artifact.
2. Fix campaign 11/Barnes & Noble brief lookup and rerun affected cases. Keep the error-severity missing-brief gate.
3. Implement per-provider-attempt rate limiting and explicit project quota/daily stopping; verify account-specific RPM/TPM/RPD before the run.
4. Keep billing disabled for the free-only claim and make the usage report distinguish configured-zero/free-tier assumption from verified actual billing; reject incompatible free-only capability overrides.
5. Before real predictions, run CODEX A's authorized small pilot only after confirming model availability, tool calling, JSON mode, image support, project tier/billing mode and rate quota. Do not use paid fallback.
6. Integrate the isolated B intelligence code with the canonical A revision, rerun the full current canonical test suite and the 37 worked sample shape/integration checks.
7. Install/run a production FFmpeg only after downloading the official-source archive and matching its sidecar version and SHA-256 locally. Keep FFmpeg 4.2.2 test-only. No audio claim.
8. Generate predictions and real reports only in A's authorized run; then build fresh archives, check contents, reconcile traces and use the current submission schema.
9. Resolve trace attribution honestly. The available rollout metadata points to A; this B audit rollout is also recorded with A's root cwd by the host. Export only authentic completed sessions after closing them.

## Unresolved risks/questions

- Where is the exact `302/198` mock report and its per-case validator/evaluator evidence? Does it use the same code/data fingerprint as `.local/round05-mock`?
- Can A confirm Google billing is disabled (not merely a declared free-tier flag), and provide the AI Studio project/model-specific quota used to set RPS and maximum daily volume?
- Should free-only configuration reject all caller-supplied capabilities or force tool, JSON, and vision support for every relevant model/task?
- Has A separately validated the Gemini endpoint's exact function/JSON request pair and actual multimodal payload shape? No model request was made here.
- Which closed session exports should be included in the final transcript? The inspected Rollout metadata's CWD does not match B.
- A production FFmpeg binary remains uninstalled/unverified; an actual rotated sample is missing; audio remains unanalyzed.
- Actual 500-row model predictions, per-case evaluator verdicts, usage/cost report, scored traces, code ZIP and transcript ZIP remain outstanding in the live submission state.

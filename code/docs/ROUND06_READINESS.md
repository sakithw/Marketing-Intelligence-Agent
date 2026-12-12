# Round 06 production readiness audit

Audit date: 2026-12-13 (Asia/Colombo). This report records verified local,
mock, public-documentation, and Orchestrate metadata checks. It does not claim
a live Gemini run or submission-ready predictions.

## Gate summary

| Gate | Finding |
| --- | --- |
| Working branch and remotes | `main`; `origin` is the private Marketing-Intelligence-Agent repository; `upstream` is the official starter. No Round 06 changes were pushed during this audit. |
| CODEX B Round 06 handoff | `C:\Project\Other\Marketing-Agent-B-R06.ready.json` was absent. B's checkout was clean on `main` at `e692712`; no R06 commits were available to import. |
| Gemini key | Present in the current process (presence only; value was not read or logged). |
| Free-only runtime flag | `MARKETING_AGENT_FREE_ONLY` was absent in the current environment. The production preflight now rejects live calls unless it is enabled. |
| Account-tier confirmation | `MARKETING_AGENT_FREE_TIER_CONFIRMED` absent. It was not set by this audit. |
| Project quotas | `MARKETING_AGENT_RATE_LIMIT_RPS` absent; current RPM, TPM, and RPD were not available from this environment. |
| Pricing configuration | `MARKETING_AGENT_MODEL_PRICES`, pricing source/date, and a run cap were absent. Public pricing is documented below, but the project tier and quota remain unverified. Free-only mode accepts an explicit `$0.00` run cap. |
| Live model calls | 0. No pilot or full run was attempted. |
| Scored AI predictions | 0/500. No root `output.csv` was generated. |

Google's current model page lists `gemini-3.8-flash` as a stable model and
documents function calling and structured outputs. Its Standard Free Tier
lists input and output as free, while also listing paid rates for the same
model. Public documentation cannot verify this API key's project tier or
available quota; Google directs developers to the AI Studio Rate Limit and
Usage dashboard for active project limits. Free Tier request contents may be
used to improve Google's products. See [model capabilities and pricing](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash),
[pricing](https://ai.google.dev/gemini-api/docs/pricing), and
[active rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).

The free-mode configuration preflight was run with only a temporary diagnostic
`MARKETING_AGENT_FREE_ONLY=true` in that command. It reported `valid=false`,
`api_key_present=true`, model `gemini-3.8-flash`, and zero network calls. It
required explicit account confirmation, a project-verified rate, a run cap,
and pricing source/date. The preflight permits a `$0.00` cap only in Free-only
mode; the persistent environment was not changed, and no confirmation was
fabricated.

## Tests and deterministic baseline

- `python -B code\tests\run_all.py`: 106 passed, 3 skipped. Skips were optional
  Pillow support and two portable-FFmpeg tests.
- `python -B code\main.py --samples`: 37/37 validators passed, 37/37 exact
  worked allocations matched, and 270/270 comparable metric rows matched.
- `python -B code\main.py --check-all`: 500/500 numerical baseline cases passed.
- Offline one-case mock pilot completed the application/evaluator path and was
  correctly rejected as `validation_failed` with `needs_review`; it made 0
  provider calls and returned no provider token counts. This is not a model
  pilot and creates no scored output.

## Mock quality audit

The preserved ` .local/round05-mock/final/traces/` directory has traces for 500
distinct cases. Aggregating those traces gives 336 `pipeline_complete`, 164
`pipeline_rejected`, 500 numerical-validation passes, and 3,010 mock calls
recorded at pipeline completion. All 164 rejections fail the independent
review schema check. The trace review events yield 336 `pass` and 164
`needs_review` case outcomes. The provider label in all 500 response events is
`mock`; token counts are not actual provider usage.

The adjacent checkpoint is not from a matching complete 500-case run: it
contains only 316 cases (206 complete and 110 failed). Those 110 have no
review verdict, while recorded per-case mock call counts range from 2 to 9.
The old CLI fixture supplied exactly two queued responses per case, including
a canned reviewer `pass`. Variable repair/review calls could shift or exhaust
that shared response queue. This explains the preserved mock-review failures;
the traces show no numerical-validation failures. The historical summary of
302 complete / 198 failed, 493 needs-review / 7 pass, and 3,479 mock calls does
not match the preserved trace and checkpoint data, so it is not treated as a
reproducible final result. No evaluator report or result table for that
historical run is available for case-by-case reconciliation.

The offline CLI fixture is now task-aware and has no finite response queue. It
always returns `needs_review` for the semantic review task and reports mock
usage separately with unavailable tokens and zero provider calls. It cannot
produce a passing mock evaluation or a scored CSV. Evaluator safeguards were
not weakened. The previous mock traces/checkpoint and the unrelated
`code/tools/integrate_codex_b_round04.ps1` remain preserved and uncommitted.
The R04 integration script is a one-time, hardcoded marker/commit importer;
its operation is complete and it is not a reusable production tool, so it was
not added to the project history.

## Gemini usage discrepancy

The previously user-reported `prompt_tokens=12`, `completion_tokens=7`, and
`total_tokens=93` implies a 74-token delta. The client preserves the provider
total, computed delta, any explicit reasoning-token detail, and remaining
unexplained tokens. A matching 74-token reasoning detail can reconcile the
fields; without it, paid-model cost is marked unknown. No redacted/raw provider
response for that historical request was supplied, so the discrepancy's
cause remains unconfirmed. This audit made no live request and has no actual
provider usage or latency to report.

## CODEX B Round 05 integration

The R05 marker in B's workspace names source commit
`8e0393ec330deb5bb849e8cc45396d2b93aef916` and documentation commit
`e692712b412a59a9287b441aeeacd2400b1244ec`. Those B commit IDs are not direct
ancestors of A's `main`, and the marker base is not in A's ancestry; the A
integration used conflict-resolved commits instead. The R05 documentation
patch matches A commit `5fac2a8bb2423f071cb6744f0ce834a12f41ef96` exactly.
Three of the five R05 source/test file blobs match A's source integration
commit `dd6384162bce66f23e69b3405571563831f708a`; the overlapping model-client
and orchestrator files differ from B's exact tree and were retained as
conflict-resolved A integration. The combined suite and numerical checks above
pass. No new B R06 files or commits were imported.

## Output contract

The challenge-specific current `problem_statement.md`, `dataset/output.csv`,
and `dataset/output_json.md` agree on this header:

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

The current challenge-specific Orchestrate metadata confirms the challenge and
required slots but does not publish a different CSV header. The generic
overview's `allocation_plan_json` wording conflicts with those three
challenge-specific sources and is treated as stale. The output schema is
resolved; no adapter change is needed.

## Submission artifacts and blockers

Live Orchestrate metadata reports the submission phase open, no uploaded
artifacts, and required slots `code-zip`, `output-csv`, and `chat-transcript`,
each ZIP/CSV as appropriate with a 50 MiB limit. It reports a submission
deadline of 2026-12-13 12:30 UTC (18:00 Asia/Colombo) and interview deadline
2026-12-13 13:30 UTC (19:00 Asia/Colombo). No upload or final submission was
performed.

No final root `output.csv`, `code.zip`, or `chat_transcript.zip` was produced.
`code/evaluation/evaluation.md` and `code/evaluation/usage_report.md` exist as
zero-byte files; they are not valid evaluator or usage reports. The only output
template stays under `dataset/`. The existing mock traces are not scored AI traces. The
current coding session is still active, so its final genuine trace export must
be collected after session closure; no trace attribution or archive is
fabricated here.

The remaining production gates are: obtain actual Free Tier/project quota
confirmation in the runtime configuration, set the project-verified rate and
pricing metadata, wait for and verify B's R06 handoff, run one successful live
case with the independent evaluator, and then complete the 500-case run under
the verified quotas. Until these gates pass, output and final submission
archives must remain ungenerated.

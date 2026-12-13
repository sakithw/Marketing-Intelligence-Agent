# Round 07 deadline-driven readiness

Audit date: 2026-12-13 (Asia/Colombo). This is a factual status report, not a
claim that the live AI system or submission is complete.

## CODEX B handoff

The R06 readiness marker was present and named one ordered B-owned commit:
`bad63d1a3697899bebaf679efee67c47d7ac9a05`, a documentation-only change to
`AI_INTERVIEW_AND_REPRODUCIBILITY.md` and the new `ROUND06_INDEPENDENT_AUDIT.md`.
Its R06 test report recorded 58 B intelligence tests passing and a 97-test
combined pinned run with one optional Pillow skip. A verified that B's
workspace was clean on `main`, reviewed the exact file list, and imported the
commit's content as `f1ab674` on A `main`; the differing commit ID reflects
cherry-picking the reviewed patch onto A's integration history. No B source
commit was available or imported. The B checkout was not modified.

## Barnes & Noble / campaign_11

The 20 case IDs in the preserved Round 05 rejection table were rechecked
against the current A backend: `case_44`, `case_150`, `case_177`, `case_180`,
`case_183`, `case_199`, `case_211`, `case_222`, `case_273`, `case_339`,
`case_407`, `case_451`, `case_458`, `case_472`, `case_557`, `case_559`,
`case_569`, `case_577`, `case_589`, and `case_606`.

All 20 bundles resolve campaign 11 to
`campaign_briefs/barnes-and-noble.md`; each has exactly one campaign-brief
evidence reference; direct `get_evidence_records` retrieval returns the brief
text (including the expected Calico Critters content); and none has a
`brief_mapping` error. The Round 06 B finding accurately describes an older
snapshot but is stale against current A `main`.

The separate report `302 complete / 198 validation_failed / 493 needs_review /
7 pass / 3,479 mock calls` still has no matching case-level report, trace set,
or run fingerprint in the inspected local artifacts. It cannot be reconciled
or attributed to specific defects. Preserved Round 05 mock artifacts disagree
with that summary and are mock-only; they are not evidence of live model
quality.

## Offline changes and verification

The Gemini client now spaces each provider attempt, including retries, accepts
numeric and HTTP-date `Retry-After`, stops on reported quota exhaustion or
retry delays beyond its 60-second local wait limit, and enforces an explicit
process-local daily provider-attempt ceiling when configured. Free-only requests require a
positive configured RPS, a positive daily attempt ceiling, the Gemini model
and endpoint, and explicit `tools`, `json_mode`, and `vision` capabilities.
The independent preflight requires these quota settings plus a zero-dollar
run cap and dated pricing metadata. The usage report identifies zero prices as
a configured Free Tier assumption and leaves actual provider billing cost
unknown; a zero price entry does not establish project eligibility or billing
state.

The request ceiling only counts attempts admitted by this client process; it
cannot read project usage from other processes or prove remaining account
quota. The client also reserves UTF-8 request-body bytes as a conservative
upper bound in a rolling 60-second input-token window. This may throttle or
reject larger requests conservatively. It is still a local estimate, not a
shared project quota meter. TPM/RPM/RPD limits and remaining quota must be
checked in the project dashboard.

Verification after the integration and changes:

- `python -B code\tests\run_all.py`: 111 passed, 3 skipped. Skips: optional
  Pillow and two tests requiring a configured portable FFmpeg binary.
- `python -B code\main.py --samples`: 37/37 validators passed, 37/37 exact
  allocations matched, and 270/270 reference metric rows matched.
- `python -B code\main.py --check-all`: 500/500 numerical baseline cases
  passed. This does not run the AI agent or generate scored predictions.
- Free-mode preflight with only a temporary diagnostic `FREE_ONLY=true` had
  zero network calls and failed closed because project Free Tier confirmation,
  RPS, remaining daily request ceiling, input TPM ceiling, run-cost cap, and
  pricing provenance were missing. The process had `GEMINI_API_KEY` present; its value was never
  read into output. The persistent environment was not changed.
- Public Google documentation currently lists `gemini-3.8-flash` as stable,
  with text, image, video, audio, and PDF inputs and function-calling and
  structured-output capabilities. This is not a check of this key's project,
  billing mode, OpenAI-compatible model access, or quota. Google's rate limits
  are project/model-specific and include RPM, input TPM, and RPD. See [model
  docs](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash),
  [pricing](https://ai.google.dev/gemini-api/docs/pricing), and [rate
  limits](https://ai.google.dev/gemini-api/docs/rate-limits).

No real application pilot, evaluator result, scored AI prediction, or full
500-case API run exists. Actual AI-completed cases: **0/500**. Actual provider
calls: **0**; provider tokens and latency: unavailable; API spend for this
turn: **$0.00 because no provider call was made**. No output CSV was generated.

## Media, reports, packaging, and submission

No checksum-verified production FFmpeg archive or executable was available in
the checkout. The old FFmpeg fixture is test-only. Audio was not analyzed.
`code/evaluation/evaluation.md` and `usage_report.md` are still zero-byte files;
they are not valid final reports. The root `output.csv`, `code.zip`, and
`chat_transcript.zip` were not produced because real predictions, per-case
evaluation, usage reports, and authentic completed trace exports are absent.
No upload or submission was made. The current Codex session remains active and
its final rollout export must be collected after closure; no B trace is claimed.

Authenticated Orchestrate metadata at audit time reports submission open, no
uploaded files, and three required slots: `code-zip` (.zip), `output-csv`
(.csv), and `chat-transcript` (.zip), each limited to 50 MiB. The submission
deadline is 2026-12-13 12:30 UTC (18:00 Colombo); the interview deadline is
2026-12-13 13:30 UTC (19:00 Colombo). No finalization was requested or
performed.

## Changes and Git

Round 07 code and documentation changes are intended for one reviewed commit
after the final regression run. The R06 B documentation content is integrated
as `f1ab674`; the previous A readiness safeguards are at
`2e6c3c83f7fabfcd1074af2ebf6e2dc78a7a399f`. The preserved untracked ` .local/`
and `code/tools/integrate_codex_b_round04.ps1` were not staged or removed.

## Open gates

1. Confirm project Free Tier eligibility and billing state outside this
   environment. Do not equate an environment flag or configured zero prices
   with confirmation.
2. Check remaining model/project RPM, input TPM, and RPD in AI Studio; configure
   conservative RPS, input TPM, and daily-attempt limits; account for other
   processes consuming the same remaining quota.
3. After those gates pass, run one representative application pilot and verify
   provider responses, tool/JSON/image behavior, backend evidence retrieval,
   independent evaluation, latency, and provider usage.
4. Reconcile the missing historical mock run artifact; verify a production
   media decoder; finish session exports; only then generate and inspect fresh
   final artifacts. Never substitute numerical baselines or mocks for AI
   predictions.

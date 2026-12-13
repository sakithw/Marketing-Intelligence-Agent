# AI interview and reproducibility notes

This note describes the AI subsystem as implemented in CODEX B. Numerical allocation and constraint enforcement remain in CODEX A's deterministic backend.

## Interview questions and grounded answers

### Why use a hybrid agent instead of asking one model for the final CSV?

The model is useful for interpreting natural-language goals, selecting relevant evidence, inspecting creative assets, and explaining trade-offs. It is not a reliable authority for arithmetic, eligibility, caps, spend, or identifiers. The agent retrieves case-scoped records through allow-listed tools, returns structured enrichment, and leaves candidate metrics and allocation acceptance to deterministic backend services. A complete alternative plan is accepted only after backend normalization/validation.

### How does the agent retrieve evidence?

The case bundle supplies stable request, ad, scope, delivery, comparison, and report identifiers. Tools expose a fixed set of bundle sections and candidate metrics. Evidence references must resolve to IDs in that case. Creative inspection accepts an ad ID and asset index from the catalog; the model cannot provide a filesystem path. Traces record the tool call and its returned evidence, with credentials redacted.

### How is historical leakage prevented?

The bundle's `as_of` cutoff is the evidence boundary. Backend queries and comparison analysis are expected to filter records at that cutoff. The semantic evaluator checks cited report and delivery dates against it. A report still pending at the cutoff is distinct from a measured zero or a later result; later evidence cannot justify the historical decision.

### Why was no model training or fine-tuning used?

The task is case-specific evidence retrieval, interpretation, and explanation. The available examples are not a sufficient or appropriate training set for a robust learned allocator. Existing model APIs can provide language and vision reasoning while backend constraints remain deterministic. Prompting, tools, validation, and test coverage address the current requirements without taking on training-data, evaluation, deployment, or maintenance risk.

### How does creative inspection work?

Text analysis receives the ad's catalog copy and CTA. Image analysis decodes and encodes local image pixels. Video analysis uses FFmpeg to extract a sparse set of timestamped JPEG frames, sends those image payloads to a vision-capable model, and restricts selection to a delivered window when the backend supplies one. It can include engagement-segment midpoints as hypothesis cues. This is sparse visual sampling: it cannot support claims about unseen frames, exact motion between frames, or audio. Audio is explicitly reported as not analyzed unless a real audio analyzer is injected.

### What makes a comparison usable?

The comparison tool retrieves records by comparison ID and uses deterministic arm metrics when supplied by the backend. It checks assignment, delivery, scope, outcome, and reporting-window evidence and classifies the design. A causal creative claim requires a valid isolated change with appropriate assignment and settled qualifying outcomes. Confounded or pending comparisons can be described as inconclusive or associative, not as proof. Peer ads are inspiration unless comparability is established.

### How are budgets and numerical constraints enforced?

The model cannot edit decision-metric rows directly. A proposed allocation must include a complete plan, supported candidate metrics, and evidence. CODEX A's normalizer checks the proposal against budget, caps, eligibility, limits, and other numerical constraints. An incomplete validator response or an invented candidate is not accepted. The numerical validator is the final authority.

### How does independent evaluation work?

The deterministic semantic evaluator checks output fields, evidence IDs and dates, creative inspection claims, scope eligibility, objective and guardrail labels, comparison status/arms, causal wording, experiment feasibility, and rationale consistency. CODEX A separately checks numerical validity. An optional model review provides another semantic pass, but its structured verdict is itself schema-checked. At most one repair is attempted; numerical changes need a passing backend validator.

### What happens when a model fails?

The model client parses structured JSON, bounds request time, concurrency, output tokens, and retries, and retries eligible transport, rate-limit, or server errors. Missing credentials fail before network access. Tool count is bounded. Runtime configuration permits zero or one semantic repair; zero disables the second correction call, and one is capped by the agent's single-repair maximum. Invalid structured output or exhausted retries becomes an explicit failure/review condition; it is not silently treated as evidence.

### How are token use and cost controlled?

Evidence context is selected through tools and deduplicated before model calls. Creative analysis is selective and cached by asset contents, model identity, prompt/settings, and video time window. Concurrent requests share one cache computation. The client records provider token counts when returned and can enforce a configured price-based cost ceiling. Without configured pricing, model IDs, and provider credentials, real cost and token savings cannot be claimed.

### What did the media and model checks establish?

Round 04's media inventory decoded 28/28 supplied MP4 files and extracted 84 opening/middle/closing JPEG frames with decoder timestamps using a locally verified FFmpeg test fixture. Round 05 rechecked representative real-frame extraction, delivered-window enforcement, and JPEG image payload wiring against A's pinned backend. This verifies decoding and request construction, not semantic model accuracy. The fixture is old FFmpeg 4.2.2 and is not recommended for production. Round 07 verified Gyan.dev FFmpeg 9.1 Windows essentials in B-only ignored tooling against its published SHA-256 sidecar. Version, portrait/landscape frame extraction, timestamps, served-window selection, JPEG encoding and missing-media failure were checked. No rotation-tag fixture was available; audio was not decoded. This proves decoding and request construction, not semantic model accuracy. No provider call or benchmark was made.

### What happened to the 20 rejected mock cases?

The preserved Round 05 rejection report recorded a `brief_mapping` warning for `campaign_11`; that report described an earlier A revision. A's explicit campaign-ID resolver was subsequently integrated. Round 07 checked all 20 case IDs from the report against the current bundle builder and `get_evidence_records`: every case returned the Barnes & Noble brief, one matching campaign-brief evidence reference, and no `brief_mapping` error. The earlier mock/evaluator result remains a historical failure for its then-current bundle and should not be relabeled as a live AI-quality result. B also corrected a report check-name mismatch and backend interface gaps discovered during the Round 05 integration audit. See the [full case-by-case audit](ROUND05_QUALITY_AUDIT.md#rejected-mock-cases) and [Round 07 readiness verification](ROUND07_READINESS.md#barnes--noble-reconciliation).
The preserved Round 05 rejection report recorded a `brief_mapping` warning for `campaign_11`; that report described an earlier A revision. A's explicit campaign-ID resolver was subsequently integrated. The Round 07 read-only check against current A `main` checked all 20 affected IDs through the current bundle builder and `get_evidence_records`: every case returned the Barnes & Noble brief, one matching campaign-brief evidence reference, and no `brief_mapping` error or cutoff leakage. The earlier mock/evaluator result remains a historical failure for its then-current bundle and should not be relabeled as a live AI-quality result. The evaluator safeguard remains intact. This verifies retrieval, not model prose. See the [full case-by-case audit](ROUND05_QUALITY_AUDIT.md#rejected-mock-cases), [Round 07 audit](ROUND07_INDEPENDENT_AUDIT.md#campaign_11-previous-finding-resolved), and [Round 07 readiness verification](ROUND07_READINESS.md#barnes--noble-reconciliation).

### What are the main limitations?

- Sparse frame sampling can miss short events or transitions; no audio model is configured.
- A dedicated rotated-video test asset was unavailable; default FFmpeg autorotation was used, and output dimensions varied across portrait and landscape media.
- B separately verified Gyan.dev FFmpeg 9.1 against its SHA-256 sidecar and tested representative real MP4 frame extraction. No rotation-tag fixture was available; audio was not analyzed.
- The semantic evaluator uses conservative string/structure checks and cannot prove all free-text claims true.
- No live model quality, latency, or cost comparison was possible without authorized runtime configuration.
- Deterministic comparison validity is only as strong as the backend service facts supplied; raw assignment records alone are not equivalent to an audited experiment.

### What was implemented with AI coding assistance?

AI assistance was used to edit the agent's media, orchestration, adapter, prompt, comparison, and reasoning-evaluation modules; add regression tests; inspect the existing schemas and backend interfaces; and draft this documentation. Tests and backend services, rather than generated claims, were used to verify behavior. No model was trained, no paid model call was made, and no model-quality result is claimed.

## Reproducibility

Run from the CODEX B checkout after setting paths appropriate to the machine. The backend root should point to a pinned, read-only CODEX A snapshot. The FFmpeg path must point to a trusted local binary.

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'code') + ';C:\path\to\pinned-A\code'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MARKETING_AGENT_TEST_BACKEND_ROOT = 'C:\path\to\pinned-A'
$env:MARKETING_AGENT_FFMPEG = 'C:\path\to\ffmpeg.exe'
python -B -m unittest discover -s code\tests\intelligence -p 'test_*.py' -v
```

The mock benchmark can be run without model credentials:

```powershell
python -B -m evaluation.benchmark --mode mock --output "$env:TEMP\marketing-agent-benchmark.json"
```

Mock results measure harness and schema behavior only. A live benchmark must use an authorized API credential, explicit spend approval, a configured endpoint/model, and the documented live-benchmark opt-in. Record the exact model IDs, run parameters, provider token usage, price schedule, failures, and evaluator output; do not compare unmeasured model quality.

For the complete challenge transcript, follow `agent_trace_instructions.md` in the repository root. Select the Codex rollout JSONL whose metadata matches the `C:\Project\Other\Marketing-Agent-B` checkout and this session, stage it under `agent-trace/codex/`, inspect for secrets/private data, then package it with the canonical `log.txt`. This working session is still active; its completed raw rollout can only be copied after the session closes. No trace export is included or claimed in this repository change.

Round 05 trace attribution found the active rollout's recorded working directory is the A checkout, despite the task being assigned to CODEX B. It is not claimed as a verified B-checkout trace. Resolve the session/workspace attribution before exporting it; do not rename or relabel it to imply a different checkout.

## Round 06: Gemini implementation, quotas, and verified evidence

CODEX A integrated a Gemini option in commit `d47644b329eae1809b9138ef050626f93fb646f9`. The code uses Google's OpenAI-compatible `/v1beta/openai/chat/completions` endpoint, Bearer authentication from an environment variable, JSON object response mode, and optional OpenAI-style tool calls. Free-only mode pins text, reasoning and vision to `gemini-3.8-flash` and has no fallback. It is guarded by a local opt-in, free-tier confirmation flag, exact endpoint/key/model settings, positive configured RPS and zero configured model prices. This describes a configuration assertion; it does not authenticate the Google project tier, disable Google billing, or prove that a request was free.

Current official Gemini pricing lists Gemini 3.8 Flash Standard free-tier token access, while paid-tier rates and model/account quotas are separate and can change. The Gemini API limits are project/model-specific (RPM, TPM and RPD), so use the AI Studio quota page for the exact project and stop at an explicit request/token/day ceiling. Current A HEAD paces each provider attempt inside the retry loop, parses numeric and HTTP-date `Retry-After`, and stops on recognized quota exhaustion. These are source-reviewed only; no provider request was made. The usage reporter records provider token details and keeps free-only estimated and actual billing cost unknown. Configured zero prices do not verify billing mode; keep billing disabled and reconcile against actual provider usage if authorized. See the [Round 06 independent audit](ROUND06_INDEPENDENT_AUDIT.md#reviewed-gemini-implementation-d47644b).

No model credentials were detected by name in this audit environment; no API call, benchmark, or production-quality claim was made. Offline mocks measure wiring and evaluator behavior only. The B intelligence suite passed 58 tests; the pinned combined numerical/integration/intelligence suite passed 97 tests with one optional Pillow skip. The earlier 37-sample test checks actual bundles and plan shapes, not semantic equivalence to reference answers.

## Round 06 interview practice questions

1. **Why hybrid AI and deterministic optimization?** Describe model work as request interpretation, evidence selection, creative inspection, comparison explanation and rationale. The optimizer and validator own spend, eligibility, caps, arithmetic and stable identifiers.
2. **How is Gemini connected?** Explain the configurable OpenAI-compatible endpoint, environment-only key, JSON-object mode, optional tools, bounded retries and no fallback in free-only mode. Be precise that API compatibility is code-inspected/offline-tested here, not a live quality benchmark.
3. **How do you manage free quotas?** Read model/project RPM, TPM and RPD from AI Studio, limit every attempt and total run volume, cap concurrency, cache analysis and stop on 429/quota conditions. Explain that zero local prices and `FREE_TIER_CONFIRMED` do not verify billing mode; billing must remain disabled for a no-charge constraint.
4. **What role does the evaluator play?** Independent checks cover schema, references, `as_of`, metric labels, eligibility and capacity, secondary limits, creative evidence, comparison quality, experiment feasibility and rationale. Numerical plan normalization/validation is a separate backend gate.
5. **How does multimodal inspection work?** Inspect catalog text and CTA directly; decode local images; extract sparse timestamped, delivered-window video frames and pass those images to a vision model when supported. Cite exact ad/source/frame. State that unseen frames, transitions, audio and brand semantics beyond evidence are limitations.
6. **How are causal A/B claims validated?** Check arm assignment/exposure/delivery, one isolated factor, same scope/audience/channel/window, settled outcomes by cutoff and denominators. Otherwise call the result descriptive/inconclusive and do not claim causation.
7. **What happens when evidence is missing?** Distinguish pending, unavailable, partial and measured zero; preserve `null`; exclude future records; reject unresolved source IDs; do not fill gaps with general marketing assumptions.
8. **What happens on model errors?** Bound timeouts, concurrency, retries, tool calls and repairs; redact errors; fail closed into review/error state on malformed output or exhausted quota. Ensure retry pacing and day quotas are enforced per provider attempt.
9. **What evidence supports quality claims?** Current Round 07 checks were 58 B intelligence tests against an isolated current A snapshot; 106 A tests passed with one optional Pillow skip; all 37 worked samples matched allocations and 270 reference metric rows; all 500 numerical baseline cases passed. Media checks verify decoding and frame payload preparation. These do not establish live semantic quality or model ranking.
10. **How were AI coding tools used?** Explain code review, implementation/test drafting and documentation support. Cite the actual local commit/log and only export authentic completed traces. Do not claim the A-cwd rollout files are B-checkout traces.
11. **What remains incomplete?** The 302/198 case-level artifact is absent; the campaign_11 lookup is fixed and its 20 cases pass bundle/evidence retrieval checks; FFmpeg 9.1 is verified in B but not installed in A; no live model benchmark or scored outputs/reports exist; live submission slots are empty; B rollout attribution is unresolved; and rotation-tag handling, audio analysis, and semantic multimodal model quality remain untested.

## Round 06 reproducibility commands

From the B checkout, point `PYTHONPATH` at B `code` and a pinned read-only A+B integration snapshot; set `MARKETING_AGENT_TEST_BACKEND_ROOT` and `MARKETING_AGENT_FFMPEG` to that snapshot and its trusted local test binary. Then run:

```powershell
python -B -m unittest discover -s code\tests\intelligence -p 'test_*.py' -v
```

For the established combined baseline, run `python -B code\tests\run_all.py` from the pinned snapshot with B `code` first on `PYTHONPATH`. Round 06 results are recorded in the independent audit. The old FFmpeg 4.2.2 imageio fixture remains test-only. Round 07 also verified Gyan FFmpeg 9.1 in B against its checksum sidecar; it is not installed in A.


## Round 07 verified updates

- Current A HEAD `2e6c3c83f7fabfcd1074af2ebf6e2dc78a7a399f`: all 20 `campaign_11` cases map by explicit campaign ID to the correct Barnes & Noble brief, with matching content/citation and cutoff checks. No duplicate fix is needed.
- Preserved mock traces reproduce 336 pipeline-complete and 164 validation-failed cases. They contain only mock responses; the claimed 302/198 run has no matching artifact. These are harness results, not model quality.
- Exact output header: `case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`.
- Live read-only submission status: three required slots (`code-zip`, `output-csv`, `chat-transcript`), each 50 MiB; no files uploaded at audit time.
- B's Round 07 suite: 58 passed against current A snapshot. A's suite: 106 passed, one optional skip; worked samples: 37 allocations and 270 metric rows matched; numerical baseline: 500/500. None is a live model benchmark.
- No rollout with CWD matching B was verified. Do not relabel A-CWD exports. Full findings: [Round 07 independent audit](ROUND07_INDEPENDENT_AUDIT.md).

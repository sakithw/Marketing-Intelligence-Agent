# Round 07: independent audit and handoff

Date: 2026-12-13 (Asia/Colombo)

## Scope

CODEX B inspected current A `main` HEAD `b5356c71d46ef7b998ae1c36988f67fb66f141d9` read-only and ran checks against an isolated snapshot. B began at `bad63d1a3697899bebaf679efee67c47d7ac9a05`. No A files were changed. No provider calls, predictions, uploads, submissions, or pushes were made.

## Marketing objectives and quality requirements

The 500 scored requests cover cost per qualifying outcome (418), net value (52), and maximum confirmed outcomes (30). Secondary metrics use `<=` and `>=` constraints; the 10 positive-share (`>=`) cases require explicit direction handling. The allocator must honor the exact objective and qualifying event, protect the guardrail, respect eligibility, caps, capacity and remaining budget, and leave unsupported spend unallocated. Pending or unavailable evidence is not zero. Net value definitions vary by case and may include contribution or incentive costs; avoid double counting returns and incentives.

Creative recommendations must separate catalog copy from observations actually made on supplied images or sampled video frames. Cite the asset/source and video timestamp; describe unobserved edits as hypotheses. Do not infer sound, unseen frames, or served delivery without window evidence. Check both copy language and audience language. Peer ads may inspire a test but cannot receive client allocation.

Use completed comparisons by `as_of` only after checking assignment/exposure, arms, population, delivery and outcome joins, settled reporting windows, and guardrail evidence. Attribute causality to one creative element only if the experiment isolates it and holds the rest fixed. Confounded, overlapping, mismatched-key or pending comparisons remain descriptive/inconclusive. A new test needs a decision-changing hypothesis, defined variable and fixed conditions, a backend cost quote, and enough time for delivery and reporting before any stated deadline. Test spend is separate from rollout unallocated budget.

## Eight-column output contract

The required CSV header is exactly:

`case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`

Nested JSON follows `dataset/output_json.md`; empty arrays are `[]`, unavailable values are `null`, and measured zero is numeric zero. Each evidence reference must resolve to a case-scoped source ID. Do not substitute older overview field aliases. The output shape alone does not establish recommendation correctness.

## campaign_11: previous finding resolved

Current A source indexes briefs by explicit campaign ID and chooses the `campaign_11` entry before name-based fallback; ambiguity fails closed. The regression test covers the Barnes & Noble punctuation mismatch. A read-only case-bundle check on current HEAD covered all 20 affected IDs: `case_44, case_150, case_177, case_180, case_183, case_199, case_211, case_222, case_273, case_339, case_407, case_451, case_458, case_472, case_557, case_559, case_569, case_577, case_589, case_606`.

All 20 resolved to `campaign_briefs/barnes-and-noble.md`; brief content and campaign ID matched, a `campaign_11` / `campaign_brief` source reference was present, and no brief mapping warning appeared. Request, brief, evidence and delivery dates inspected were no later than each `as_of`. No other client's brief was selected. This verifies bundle retrieval, not final model prose/predictions. **Resolved; B recommends no duplicate fix.**

## A's current Gemini Free Tier implementation

Source reviewed: A `code/agent/model_client.py` at current HEAD and `code/docs/ROUND06_READINESS.md`.

The configured client uses Google's OpenAI-compatible endpoint; free-only pins text, reasoning and image tasks to `gemini-3.8-flash`, blocks fallbacks, and requires an exact endpoint/key-variable/model configuration, operator-set free-tier confirmation, positive RPS, daily-attempt and input-TPM ceilings, zero-price configuration, and `tools`, `json_mode`, and `vision` capability values. However, `ModelConfig.from_env` silently defaults all three values to `True` when none are supplied, so the enforcement check is not independent evidence of model capability; a caller can accidentally satisfy it by omission. It rejects explicit false overrides, but the current regression test does not establish rejection of missing capability declarations. A should require separately verified positive capabilities (or clearly label the defaults as unverified) before live multimodal/tool use. It constructs OpenAI-style tool calls and JSON object mode when enabled, and parses tool calls and usage metadata.

Round 06 concerns about pacing and retry parsing are resolved in this HEAD: each provider attempt (including retries) is paced; numeric and HTTP-date `Retry-After` values are parsed; waits beyond the allowed retry horizon stop instead of retrying early; recognized quota-exhaustion errors stop retries. Capability flags are checked in free-only mode. The usage report retains input/output/reported-total/reasoning/delta data and represents unknown costs as unknown rather than asserting that local zero prices prove no bill. These observations are source review only, not a provider test.

Actionable limits:

- Free-tier confirmation, endpoint/model allow-list, RPS, daily request-attempt and TPM ceilings are configuration assertions. They do not query or authenticate the Google project's billing state or quota. Verify billing is disabled and current model/project limits in the exact AI Studio project before A's separately authorized run; do not treat local zero pricing as a billing guard.
- Input TPM admission uses serialized request byte length as a conservative token proxy, not Google's tokenizer or quota response. Validate configured limits against the current project quota and observed provider usage. Daily cap counts provider attempts (including retries), which is conservative.
- The capability gate has a specific gap: absent `MARKETING_AGENT_MODEL_CAPABILITIES` silently becomes all-true for the pinned model; explicit false values fail, but absent values pass. Fix the default/validation semantics and add a no-capability-declaration preflight test. Capability flags and request construction also do not prove the deployed model/account accepts the exact tool schemas, JSON mode, image payload, or video-frame workload. Verify in A's authorized bounded Free Tier pilot only.
- Earlier usage reported input 12 + output 7 against total 93 (74 tokens unexplained). No corresponding raw provider response was found in B; preserve the discrepancy unless a genuine record reconciles it.
- Do not claim real token/cost quality until a full run's per-call usage, retries, failures, model IDs, and reports reconcile. No API benchmark or provider call occurred in this audit.

## Mock artifact reconciliation

| Artifact | Evidence/counts | Meaning |
|---|---|---|
| Preserved Round 05 mock traces in A's unusual ` .local/round05-mock/final/traces` directory | 500 case traces; 500 responses labelled `mock`; terminal pipeline statuses 336 complete / 164 validation_failed; 500 numerical validation pass events; A's matching report lists 336 semantic pass / 164 needs_review | Offline harness/mock behavior only. `complete` or mock `pass` is not genuine AI quality. Numerical checks are independent. |
| Partial checkpoint | 316 records, fingerprint `fa4b43053a960426481867f91550abf6501e4c16406ce5a9fc3c53a9ebc83990`; 206 complete / 110 validation_failed | Partial artifact, not the complete 500 trace run. Do not combine. |
| Round 06 offline smoke | One `case_01`; validation_failed, numeric pass, two semantic needs_review checks, one `OFFLINE_MOCK` response | Intentionally does not manufacture a quality pass. |
| Historical 302/198 aggregate | No matching full trace set or case-level report found | Not reproducible from preserved artifacts. Historical 493 review / 7 pass / 3,479 mock-call figures likewise lack a matching artifact here. |
| Real provider results | None verified | Zero provider calls and zero scored model predictions in the reviewed readiness artifacts. |
| Numerical/regression checks | Current A isolated snapshot: 500/500 `--check-all`; 37/37 worked allocations; 270/270 metric rows; 106 A tests passed, 1 optional Pillow skip. B intelligence suite against that snapshot and FFmpeg 9.1: 58 passed. | Deterministic/backend regression only; not semantic AI accuracy. |

The 500 trace files include two reasoning evaluation events per case (1,000 events); count cases separately from events. Preserve original reports, traces and fingerprints; do not rewrite historical results to agree with this reconciliation.

## Media and decoder readiness

Earlier inventory: 60 JPEG and 28 MP4 assets. B downloaded Gyan.dev FFmpeg essentials for Windows, version 9.1, and verified the archive against its published SHA-256 sidecar: `835b9a733445ba7a56a37a26cf7bde84e2f3ce7da2a8ec984276bb2abb1b922c`. The archive and extracted `ffmpeg.exe`/`ffprobe.exe` live under B's ignored `.venv/tools/ffmpeg-9.1/`; nothing was installed in or copied to A.

Version checks passed. Direct tests on portrait and landscape clips verified frame decode, JPEG encoding, PTS timestamps and served-window selection. Representative clips: 360x450 and 640x360, each duration 15.019 s; requested 6.809 s, frame PTS 6.840174 s inside served window. Missing media returns unavailable. Inventory metadata: 24 portrait, 1 landscape, 3 square. No rotation-tag fixture was present, so rotated-metadata autorotation is unverified. Audio was not decoded or analyzed. B intelligence suite passed with these executable paths. This proves media decoding/request construction only; no semantic model vision/video analysis occurred.

Provenance: [FFmpeg download page](https://ffmpeg.org/download.html), [Gyan.dev Windows builds and sidecars](https://www.gyan.dev/ffmpeg/builds/).

## Live submission and exact artifacts

Read-only live Orchestrate context for `hackerrank-orchestrate-december26` / `are-the-campaigns-working` reports `submission_open`, no uploaded artifacts, no completed steps, and three required slots, each 50 MiB maximum: `code-zip` (`.zip`), `output-csv` (`.csv`), and `chat-transcript` (`.zip`). Reported cutoff: 2026-12-13 12:30 UTC; interview window ends 2026-12-13 13:30 UTC. No mutation/upload/finalization was performed.

- Fresh `code.zip`: runnable source, prompts, dependencies, README/reproduction command, `evaluation/evaluation.md` with one genuine verdict and reason per scored case, genuine full-run `evaluation/usage_report.md`, and scored traces. Exclude data/evidence, credentials, `.env`, `.git`, environments, caches and stale/nested archives. Inspect members and size (<50 MiB).
- Root `output.csv`: generate through the documented solution API; include all 500 IDs, exact header and valid compact JSON. Never hand-edit.
- `chat_transcript.zip`: authentic `log.txt` and `agent-trace.zip` at archive root; trace ZIP contains reviewed, relevant, completed exports under harness-specific paths. Preserve rollout provenance and do not invent/relabel attribution.

A's current readiness report says predictions/output and archives are absent and evaluation/usage report files are empty. Live state has no uploaded files. These remain blockers.

## Trace attribution

Metadata-only scan found four candidate rollouts on Dec 13 with recorded CWD equal to A's checkout, not B. This current audit rollout also records A's CWD. A separate portfolio-CWD rollout is unrelated. No B-CWD rollout was verified, copied, renamed, or exported. Do not claim B session attribution absent matching metadata. This turn is recorded in B checkout `log.txt`; the canonical A checkout log was intentionally not changed because A was read-only. A must integrate the authentic B log entry into the primary transcript without reconstructing or overwriting prior entries. Export only completed sessions after closure and review staged copies for secrets/private data; preserve originals.

## Tests and quality boundary

- Campaign_11: 20/20 bundle checks passed for explicit mapping, correct content/IDs, source reference, and cutoff.
- A isolated current snapshot: 111 tests passed, 1 optional Pillow skip (with FFmpeg 9.1 paths configured); 37 samples had 37 allocation and 270 metric matches; 500 numerical baseline cases passed.
- B against current A snapshot: 58 intelligence tests passed with verified FFmpeg 9.1.
- Direct media checks: representative portrait/landscape decode, timestamp/window and JPEG checks; missing asset fail-closed. No audio, rotation-tag, or model analysis test.
- No Gemini/provider calls or paid expenditure; no production benchmark.

## Follow-up for CODEX A

1. Before the live run, confirm the exact key's project is on Free Tier with billing disabled and verify current model/project RPM, TPM, RPD and full-run call volume including retries/repair/media. No paid fallback.
2. Make free-only capability validation fail closed when the tool/JSON/vision declarations are absent; add an offline regression for absent declarations. Then, in the authorized bounded pilot, verify model availability, real tool calling, JSON response mode, and actual image/video-frame payload handling. Record failures and exact model/version; keep all safeguards.
3. Preserve and explain the 74-token discrepancy or label it unexplained; cost stays unknown absent verified provider accounting.
4. Keep campaign_11 ID resolution and 20-case regression; no duplicate change from B.
5. Preserve real per-case verdicts, 500 scored traces, token report and numerical checks separately; do not describe mock PASS as AI quality.
6. Generate all output through the API, assemble fresh archives under 50 MiB, inspect every archive member, and satisfy live required slots. No files had been uploaded at audit time.
7. Resolve authentic trace attribution and include all relevant coding/review assistants; do not relabel A-CWD rollouts as B. Integrate B `log.txt`'s actual Round 07 entry into the canonical primary log before transcript packaging.

## Risks and unresolved questions

- Which project/account-specific quotas and billing state apply to the configured Gemini key? Does the daily cap include enough budget for the complete run and retries?
- Does the current model/account accept the actual function, JSON and multimodal message shapes, and will free-only capability validation require an explicit verified declaration rather than silently defaulting to true? This audit made no provider calls.
- Is there a raw provider response that explains the 74-token delta?
- Where is the per-case report matching 302/198? Current preserved mock artifacts produce a distinct 336/164 run and cannot be combined.
- Output, per-case evaluation, usage report, archive, and genuine B-CWD trace are not verified/present in live submission.
- Rotation-tag autorotation, audio understanding, and semantic video/image analysis remain untested.

Official references: [problem/output contract](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/problem_statement.md#required-output), [JSON guide](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/dataset/output_json.md), [submission](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/SUBMISSION.md), [trace instructions](https://github.com/interviewstreet/hackerrank-orchestrate-december26/blob/main/agent_trace_instructions.md), [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai).

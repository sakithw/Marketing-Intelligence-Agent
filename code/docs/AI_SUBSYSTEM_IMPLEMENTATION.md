# AI intelligence subsystem · Round 03

**Owner:** CODEX B. **Status:** Implemented and checked offline against the pinned CODEX A backend commit `ee471b549e96ba48efefc607cbbd41359f788a6a`. No model provider was configured, no paid API call was made, and no final scored predictions were generated.

## Public interfaces

Add `code/` to `PYTHONPATH` and import:

- `agent.enrich_plan(bundle, base_plan, model_client, services=None)` enriches the official eight-column numerical plan with cited reasoning. It preserves allocation and metric fields unless a proposed complete allocation is accepted by an independent backend validator.
- `agent.BackendServices` injects deterministic service callables without requiring a partially integrated application. Signatures are `candidate_metrics(bundle)`, `comparison_metrics(bundle, comparison_id)`, `comparison_validity(bundle, comparison_id)`, `video_windows(bundle)`, `experiment_feasibility(bundle, proposal)`, and `plan_validator(bundle, complete_candidate_plan)`.
- `agent.adapt_backend_bundle(bundle, services=None)` exposes candidate evidence maps, comparison metric/validity maps, normalized video-window rows, source-indexed evidence, and capability status. It does not recalculate marketing metrics.
- `comparisons.analyze_comparison(bundle, comparison_id)` reports assignment/design validity, cross-arm delivery problems, scope/language differences, reporting-window consistency, served creative differences, and deterministic arm metrics only when supplied.
- `comparisons.classify_test_feasibility(result)` copies both-arm quote, fee, residual, timing, budget, and deadline fields without estimating missing values.
- `creative.analyze_image`, `creative.analyze_video`, `creative.summarize_creative_text`, and helpers in `creative.media` provide local asset handling and model-backed structured descriptions.
- `evaluation.reasoning.evaluate_reasoning(bundle, plan, model_client=None)` runs mechanical checks before an optional independent model review. `evaluate_with_repair` permits at most one repair; numerical changes require a passing complete backend-normalized plan.
- `agent.trace.record_numerical_validation(case_id, result)` lets CODEX A append its independent numerical verdict to the same per-case trace.
- `evaluation.benchmark.run_benchmark(...)` runs the representative offline harness or an explicitly enabled live benchmark.

Tool calls are allow-listed, argument shapes are checked, paths come only from catalog-linked records, and the total is capped at eight calls over three rounds. Dataset text is untrusted evidence, not instructions. Unknown evidence IDs, invalid proposed outputs, unavailable services, model errors, and media failures do not trigger fabricated responses.

## Compatibility with the pinned numerical backend

`backend.repository.build_case_bundle(case_id, dataset_dir)` returns the request and cutoff-visible arrays. The pinned record names include:

- Ads: `ad_id`, `campaign_id`, `ad_copy`, `cta`, `media_path`, `ad_source`, `brand`; the repository adds `media_paths`, `media_paths_resolved`, and `media_exists`.
- Scopes: `scope_id`, `case_id`, `country`, `region`, `audience`, `platform`, `channel`, `device`, `os`, `language`, `age_band`, `eligible`, and `max_spend_usd`.
- Deliveries: `delivery_id`, `scope_id`, `ad_id`, `delivery_date`, `spend_usd`, and `evidence_role`.
- Outcome and guardrail rows: stable `report_id`, `delivery_id`, `reported_on`, status/settlement fields, qualifying `event`/`stage`/`count`, and guardrail `metric`/`numerator`/`denominator`/`window_days`.
- A/B assignment rows: `comparison_id`, `arm_id`, `delivery_id`, `assignment_method`, `changed_element`, `held_fixed`, and `reported_on`.
- Video engagement rows: `segment_report_id`, `delivery_id`, `segment_start_ms`, `segment_end_ms`, `playbacks_at_start`, `playbacks_at_end`, `cta_clicks`, and `reported_on`.
- Evidence references use `source_id`, `source_type`, and `detail`. `as_of` is an ISO date and the repository already excludes later evidence.

`backend.metrics.candidate_metrics(bundle)` supplies `ad_variant_id`, nested `scope.scope_id`, `primary`, `secondary`, and `evidence_source_ids`. `plan_budget(bundle)` returns the official columns in `contracts.output.OUTPUT_COLUMNS`; the public `decision_metrics_json` intentionally omits the candidate evidence IDs, so the adapter obtains them from `candidate_metrics` and matches by ad/scope. Missing values remain null, zero remains zero, and status is retained.

The pinned bundle does **not** provide `comparison_results`, machine-readable comparison validity facts, `video_windows`, or an experiment feasibility quote service. The adapter reports each as unavailable unless CODEX A injects it. Raw comparison assignment notes remain available. No comparison arm rate is calculated by CODEX B. The ad records contain no copy-language field; scope language is available but copy language remains an inspection/review requirement.

The pinned `evaluation.numerical.validate_plan` returns a structured `verdict` (`pass`/`review`/`fail`), checks, errors, and warnings, but no `normalized_plan` property. The adapter accepts only `verdict=pass` for a complete candidate in the exact output-column order, then returns that unchanged, independently validated candidate as the normalized plan. Boolean-only results, partial plans, and non-pass verdicts are rejected. The numerical fields in the base plan are never edited as creative enrichment.

The compatibility integration test built bundles and plans for all 37 worked requests and checked candidate/evidence ID joins, output shape, the reasoning evaluator, comparison availability, and numeric baseline behavior. Representative end-to-end coverage includes pending evidence, cost-per-outcome, confirmed-outcome maximization, net value, real image paths, completed and confounded comparison examples, and future-test requests.

## Creative and media behavior

Image input is bounded by file size, decoded and resized with Pillow where present, or Windows GDI+ via PowerShell when Pillow is absent on Windows. JPEG dimensions and format are returned; `decoded_locally` distinguishes a full local pixel decode from a header-only fallback. The exact image bytes are base64 encoded for multimodal requests. Non-Windows systems without Pillow can send a JPEG unchanged after a bounded JPEG-header parse, but do not claim local decoding/resizing. Unsupported or unreadable formats fail explicitly.

Video metadata uses ffprobe when present. Without it, a standard-library ISO-BMFF reader reports MP4 duration, frame dimensions, approximate frame rate, and audio-track presence with `decoded_frames=false`. Actual frame extraction still requires ffmpeg (or a replacement injected by the application). When extraction is unavailable, the asset tool returns a metadata-only result. Metadata or track presence is not a claim that frames or sound were inspected.

Frame selection keeps opening, midpoint, and closing anchors, then prioritizes in-window engagement segment midpoints using CTA clicks relative to starts. A provided per-delivery window clamps all timestamps; invalid bounds produce no frames. Each timestamp is linked to matching `segment_report_id` values, and each supplied segment receives an explicit validity status. When a delivery is known but its delivered-window record is missing, the result says `delivery_window_status=unavailable`; when inspection is only at the ad/source level without a delivery ID, it says `not_delivery_scoped`. Creative language must describe a source-asset review, not claim the selected segment was served. Sparse frames do not establish full video continuity. Audio is not analyzed unless a real injected audio analyzer is called.

The shared disk cache is content-addressed by media bytes, prompt hash, model/provider, copy/CTA, ad/path, video window, segment IDs/metrics, and audio settings. Same-key work is single-flight within a process; writes are atomic and the cache defaults outside the repository. This prevents redundant image/model work across cases without reusing observations across changed evidence context.

### Round 03 media inventory check

- **60/60 JPEG files** decoded and multimodally encoded through the installed Windows GDI+ path; no failures. A final `max_side=640` pass resized 5 files; every output reported actual source and encoded dimensions. Total source size was 2,127,028 bytes and re-encoded output size was 2,211,767 bytes.
- **28/28 MP4 files** passed local ISO-BMFF metadata parsing; no malformed/missing core metadata was found. All 28 reported an audio track, but audio was not listened to or transcribed.
- The Video Understanding service returned metadata for all 28 MP4s. A Starbucks 10.005-second clip was directly inspected at 0, 2, 4, 6, and 8 seconds. Those frames show a drink handoff/rewards opener, “Coffee break?” copy, an order-ahead phone screen, a pickup-time selector, and an app-download end card. This direct inspection is separate from local ffmpeg decoding.
- Local ffmpeg/ffprobe and Pillow are absent. Local video frame extraction, Pillow-based decoding, and audio analysis therefore remain unavailable; the tested local fallback is Windows GDI+ for JPEGs and the MP4 metadata parser only.

## Comparison and experiment rules

The classifier uses only assignment rows at or before `as_of`. It detects shared deliveries, affirmative audit notes for unlinked retries, household/repeat-shopper contamination, audience expansion, outcome-key mismatches, unsettled verification, scope differences, creative confounds, labeled language mismatch, and unequal outcome/guardrail windows. Negated audit notes are not automatically treated as contamination. Missing language labels are exposed as copy-language unverified, not as proof that languages match.

Statuses distinguish isolated one-element randomized effects, whole-ad comparisons, observational associations, invalid comparisons, and inconclusive evidence. A comparison is `analyzed` only when design/scope/window checks and settled primary and secondary arm metrics support it. Invalid evidence is never pooled. Client/peer creative is compared by catalog records, while performance is interpreted only from deterministic backend arm results.

Future tests require control, treatment, one intended change, fixed audience/placement/offer/CTA/language, primary metric, secondary guardrail, minimum decision criteria, and switch rule. Cost per arm, fees, residual budget, reporting time, and deadline feasibility must come from the injected backend service. Missing service output yields `unavailable` or `incomplete` with null values; no cost/deadline arithmetic is invented.

## Model provider configuration

The client is standard-library Python and speaks an OpenAI-style `/chat/completions` endpoint with bearer auth. A compatible gateway can route to text and vision models. Direct native provider protocols that do not implement this endpoint/auth format need an adapter; no final provider has been selected.

Runtime environment settings:

- `MARKETING_AGENT_API_BASE_URL`, `MARKETING_AGENT_API_KEY_ENV` (defaults to variable `MARKETING_AGENT_API_KEY`), and that named secret variable.
- `MARKETING_AGENT_TEXT_MODEL`, `MARKETING_AGENT_VISION_MODEL`, `MARKETING_AGENT_REASONING_MODEL`, `MARKETING_AGENT_FALLBACK_MODEL`.
- `MARKETING_AGENT_MODEL_CAPABILITIES` JSON by model (`tools`, `json_mode`, `vision`); set explicitly when provider capabilities differ.
- `MARKETING_AGENT_MODEL_PRICES` JSON by model with input/output USD per million tokens, and optional `MARKETING_AGENT_MAX_COST_USD` total circuit breaker. Cost enforcement requires prices for every selected model; each request reserves a conservative byte-based input upper bound plus its maximum output tokens. Actual provider usage is reported separately.
- `MARKETING_AGENT_TIMEOUT_SECONDS`, `MARKETING_AGENT_MAX_CONCURRENCY`, `MARKETING_AGENT_MAX_TOKENS`, `MARKETING_AGENT_RETRY_LIMIT`, `MARKETING_AGENT_RETRY_BASE_SECONDS`.
- `MARKETING_AGENT_DATASET_DIR`, `MARKETING_AGENT_CACHE_DIR`, `MARKETING_AGENT_TRACE_DIR`.

The client honors numeric `Retry-After`, retries bounded 429/5xx/transport failures with backoff, serializes cost reservations under lock, and records successful/failed calls, retries, tokens, latency, configured-price cost estimates, and budget estimates. API keys and authentication headers are never traced. No runtime model API key, endpoint, or model is configured in this workspace; no live benchmark was run. HackerRank OAuth and ChatGPT subscription access are not accepted as API credentials.

## Benchmark harness

The representative set defaults to `case_01`, `case_02`, `case_03`, `case_04`, `case_09`, `case_27`, `case_32`, `case_33`, `case_636`, and `case_637`. It covers cost-per-outcome, pending evidence, confirmed outcome maximization, net value, creative inspection, completed and confounded comparisons, peer comparison, and future experiments. It records structured output, evidence grounding, evaluator checks, backend numerical verdicts, tool calls/results, failures, retries, latency, provider tokens/cost, and measured context bytes removed plus a byte-derived token estimate.

Offline command from the combined CODEX A checkout:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'code')
python -B -m evaluation.benchmark --mode mock --output "$env:TEMP\marketing-agent-benchmark.json"
```

Mock outcomes are transport/harness verification only and are explicitly marked as not model-quality scores. Live mode is blocked unless the operator has authorized the spend, provides `MARKETING_AGENT_ALLOW_LIVE_BENCHMARK=1`, a configured model/API key, and runs `python -B -m evaluation.benchmark --mode live --models model-id --output <path>`. No live benchmark score or provider recommendation is claimed.

## Independent evaluator and traces

Mechanical checks cover the exact output fields and arrays, finite allocation values, objective/guardrail names, pending-vs-zero semantics, scope eligibility, allocation-to-metric support, signed net-value instruction status, evidence ID/date grounding, creative claim labels/citations/inspection evidence, completed-comparison validity, causal claims, and experiment feasibility status. If model review is enabled, a missing verdict/check schema fails closed; an independent model can return actionable correction instructions. One repair is allowed, and changes to allocation/metric fields require a complete passing numerical validator response.

Per-case JSONL traces default to the OS temporary directory and record model responses/usage, tool arguments/results, retrieved evidence, inspected media observations and timestamps, context-size savings, failures, repairs, reasoning verdict/checks, and final allocation summary. `record_numerical_validation` is the CODEX A hook for the independent math verdict. Raw prompts may contain campaign data; keep trace paths local and out of Git. Never include credentials or authentication headers.

## Verification commands

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'code')
$env:PYTHONDONTWRITEBYTECODE = '1'
python -B -m unittest discover -s code\tests\intelligence -p 'test_*.py' -v
python -B -m unittest discover -s code\tests\backend -p 'test_*.py' -v
```

Round 03 offline checks: **47 intelligence/compatibility tests** and **16 pinned backend tests** pass in the isolated pinned snapshot; all 37 worked samples pass numerical validation (`37/37` exact allocation matches; `270/270` comparable metrics). Mock benchmark smoke is included in compatibility tests. No tests or benchmark invoked a paid/live provider.

## CODEX A integration notes and remaining limits

1. Pass the actual `build_case_bundle` and `plan_budget` results to `enrich_plan`; no field rename is needed. The adapter auto-uses pinned `backend.metrics.candidate_metrics` when importable.
2. Inject arm metrics/validity facts, delivered video windows, experiment quote/timing, and any successor validator through `BackendServices`; the agent reports unavailable service states instead of assuming values.
3. The pinned numerical validator's `verdict=pass` is mapped to the unchanged complete candidate plan because it has no normalized-plan field. If a successor returns `valid` plus `normalized_plan`, that explicit normalized object is preferred.
4. Call `record_numerical_validation(case_id, verdict)` after CODEX A's independent validator so traces contain both semantic and numerical checks.
5. Keep Pillow and ffmpeg/ffprobe optional dependencies documented in packaging. On Windows the tested GDI+ fallback handles actual JPEG pixel decoding/resizing; portable resizing still requires Pillow. MP4 local frame decoding/extraction still requires ffmpeg or an injected decoder.
6. Language labels are not present on the pinned ad rows; do not automatically infer copy-language equality from audience-language fields.
7. The benchmark remains unscored for real model quality until an authorized provider is configured and a bounded live benchmark is explicitly approved and executed.

## Round 04 verification addendum

The video path can use an explicit executable argument, `MARKETING_AGENT_FFMPEG`, or `ffmpeg` on `PATH`; `MARKETING_AGENT_FFPROBE` configures the optional probe binary. The tested local smoke decoder was extracted from the PyPI `imageio-ffmpeg` 0.8.2 Windows 32-bit wheel after checking its PyPI SHA-256 and provenance. It contains FFmpeg 4.2.2. It was kept in the user temp directory, not the repository. This older decoder is a local verification fixture, not a recommended production pin. A production deployment should provide a maintained, trusted Windows FFmpeg build and record its version and digest. The application has no bundled binary dependency.

With that executable, all 28 supplied MP4s were decoded locally at opening, middle, and closing positions: 84 JPEG frames total, with reported decoder PTS and dimensions. A delivery-scoped integration test also confirms actual JPEG data URLs reach the mock vision request, only within the supplied video window. An engagement-linked case_24 check selected `video-segment_253` (0–3.95s, 63 CTA clicks), extracted a frame at the 1.975s segment midpoint, and verified the segment lies inside its linked 0–25.92s served window. Frames are sparse evidence and do not establish unseen transitions or audio content. Audio remains `not_requested` or `not_analyzed`. The smoke run observed 360x360, 360x450, 360x640, and 640x360 output frames; FFmpeg's default autorotation is retained. A dedicated rotated metadata test asset was not available, so rotation-tag behavior is not independently verified.

The semantic evaluator now checks explicit creative language against scope language labels, quoted timestamps against this-run decoded frames and the served window, peer-performance attribution, textual creative observations against inspection output, completed-comparison arms and both metric names, request outcome consistency, feasibility facts, rationale contradictions, uncertainty disclosure, and cutoff/evidence IDs. These are conservative checks; they do not replace a human or independent vision model's semantic judgment. The mutation suite deliberately combines invented visual/time/language/peer claims, future evidence, non-isolated causal language, missing arms, wrong outcome, unpriced/infeasible experiment, contradictory rationale, omitted uncertainty, and a fabricated evidence ID.

The actual pinned CODEX A backend was loaded read-only for the integration run. The adapter reads candidate metrics and settled comparison results, preserves stable source/media IDs, obtains delivered video windows and precomputed experiment feasibility, and invokes the pinned normalizer for candidate acceptance. Comparison validity remains `raw_assignments_only` unless an explicit validity service is injected; the agent's local classifier is not a substitute for a deterministic backend audit. Deliberately invented ad/scope allocation proposals are rejected by the pinned numeric normalizer, while the baseline plan is accepted. The backend still owns all arithmetic, caps, budget balance, and final acceptance.

No model endpoint, model ID, or model API credential was configured for this session. The environment was checked by variable-name presence only; no secret values were printed. No live or paid calls were made, and no model-quality scores or provider recommendation are available. The mock benchmark validates transport, request shapes, parser behavior, tool handling, and evaluator wiring only. Repeated image/video analysis is content/settings/model/window keyed and single-flight cached; video keys include the frame extraction version and served window. The agent bounds tool calls and repair attempts. Across 37 worked-case bundles, context selection/deduplication reduced serialized context from 1,019,116 bytes to 594,334 bytes (424,782 bytes; 41.68%). The implementation's token estimate is a coarse four-bytes-per-token heuristic (about 148,584 estimated tokens across those contexts); this is not provider-reported billing usage. Cache-hit and concurrency tests verify one shared computation for identical work. Actual model token and cost savings remain unmeasured without a provider.

Round 04 regression uses the command above with `MARKETING_AGENT_FFMPEG` and `MARKETING_AGENT_TEST_BACKEND_ROOT` set to the B decoder and the pinned A checkout. The combined run includes the 37 worked-sample semantic pass and actual backend adapter checks. Separate official A numerical regression results remain CODEX A's responsibility.

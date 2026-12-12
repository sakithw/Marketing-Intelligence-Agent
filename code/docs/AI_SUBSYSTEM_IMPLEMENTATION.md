# AI Intelligence Subsystem — Round 02

**Owner:** CODEX B. **Status:** Implemented offline-capable subsystem; integration with CODEX A remains pending.

## Public interfaces

Add code/ to PYTHONPATH and use:

- agent.orchestrator.enrich_plan(bundle, base_plan, model_client): returns a Python-object output plan. It enriches comparison, creative, evidence-reference, and rationale fields. If model execution fails, it returns the base plan.
- evaluation.reasoning.evaluate_reasoning(bundle, plan, model_client): performs mechanical checks first, then an independent structured reasoning review when a model client is provided.
- evaluation.reasoning.evaluate_with_repair(..., repair_callback, max_attempts=1): supports at most one repair and re-evaluation. The callback must validate changed plans through CODEX A.
- agent.set_allocation_validator(fn): injection point for CODEX A’s numerical validator. Otherwise the orchestrator attempts to load evaluation.numerical.validate_plan.
- comparisons.analyze_comparison(bundle, comparison_id) and comparisons.classify_test_feasibility(backend_result): classifies comparison design/audit status and exposes feasibility already calculated by the backend.
- creative.analyze_image(...), creative.analyze_video(...), and helpers in creative.media: local media processing and structured observations. The agent’s inspect_creative_asset tool uses only catalog media paths under the configured dataset root.

The bounded tool allow-list retrieves bundle sections, creative catalog rows, catalog-linked images/videos, comparison audit records, delivery-linked video segments, and known evidence IDs. Model arguments cannot run SQL or supply filesystem paths. Tool calls are capped at 8 across 3 rounds; schema/evidence-ID repair is attempted once. Provider/media failures fail closed to the numerical base plan or an explicit unavailable result.

The model can propose a new allocation, but the proposal is accepted only when each ad/scope candidate already has backend decision metrics and evidence in the base plan, and CODEX A’s validator returns a complete normalized plan. A bare boolean pass is not enough because unallocated budget and metrics may need recalculation. Model output cannot overwrite primary/secondary metrics.

## Model client and configuration

The production client uses Python standard-library HTTP/JSON and an OpenAI-compatible chat completions endpoint. It supports JSON object responses, tool calls, configurable concurrency/timeouts/token limits, model capabilities, bounded 429/5xx/transport retries with exponential backoff and jitter, redacted provider errors, actual provider token usage, and estimated cost when configured prices are available. Per-call metadata includes case, task, model, latency, retries, tokens, and estimated cost. Cache hits do not count as calls. If token usage or prices are missing, cost is null rather than invented.

Set configuration only in the runtime environment. The supported settings include:

- MARKETING_AGENT_API_BASE_URL
- MARKETING_AGENT_API_KEY_ENV and the named secret variable (defaults to MARKETING_AGENT_API_KEY)
- MARKETING_AGENT_TEXT_MODEL, MARKETING_AGENT_VISION_MODEL, MARKETING_AGENT_REASONING_MODEL, MARKETING_AGENT_FALLBACK_MODEL
- MARKETING_AGENT_TIMEOUT_SECONDS, MARKETING_AGENT_MAX_CONCURRENCY, MARKETING_AGENT_MAX_TOKENS, MARKETING_AGENT_RETRY_LIMIT, MARKETING_AGENT_RETRY_BASE_SECONDS
- MARKETING_AGENT_MODEL_CAPABILITIES as JSON keyed by model with booleans such as tools, json_mode, vision
- MARKETING_AGENT_MODEL_PRICES as JSON keyed by model with input/output USD per million tokens
- MARKETING_AGENT_DATASET_DIR, MARKETING_AGENT_CACHE_DIR, MARKETING_AGENT_TRACE_DIR

The fallback model is selected only when no task/text model is configured; provider errors do not silently trigger an unbudgeted model. The HackerRank MCP OAuth token is never used as a model API key. No API endpoint, key, or model was configured in this workspace, so no live model call was made.

## Creative and media behavior

Copy/CTA analysis uses catalog text and does not claim performance from wording. Image analysis sends a local image data URL with the ad copy/CTA. Pillow is used for resizing when installed; otherwise source bytes are preserved. Video metadata/frame extraction uses ffprobe and ffmpeg. Frame selection includes opening, middle, ending, and relevant supplied engagement segments, clamped to a provided delivered window. The result records exact timestamps and the analyzed window.

Analysis caching is content-addressed by media bytes, prompt hash, copy/CTA, settings, model version, and (for video) time window and relevant segment metrics. Writes use temp files and atomic replacement. Caches and per-case JSONL traces default to the OS temporary directory, outside Git. Traces record calls, tool arguments/results, evidence, media paths/timestamps, model metadata, retries, validation, and final summary. Secret-shaped values and credential-keyed fields are redacted.

Audio is marked not requested or not analyzed unless an audio track exists and a real audio analyzer is injected. No audio claim is inferred from frames.

This checkout has no Pillow, ffprobe, or ffmpeg. Tests encoded a supplied Target JPEG and passed it through a mocked vision response. A Starbucks MP4 was separately inspected through the available Video Understanding tool: 10.005 seconds, 360×640, 30 fps, audio present; sampled frames showed the customer/drink shot, order-ahead phone screen, pickup-time selector, and end card. Audio was not analyzed. Local MP4 frame extraction and actual Pillow resizing remain unavailable in this environment.

## Comparison intelligence

The classifier filters comparison assignments by reported_on <= as_of, groups every delivery by comparison/arm, and inspects free-text assignment, changed-element, and held-fixed notes. It flags unlinked retries, audience expansion, overlap, repeat shoppers, outcome-key mismatches, and open verification. It only calls an effect isolated when assignment is randomized/reconciled, one changed element is identified, and audience/placement/offer controls are explicit. Multi-element, language, CTA, media, and offer changes are at most whole-ad comparisons. Unknown assignment is observational; missing settled arm metrics is inconclusive. It does not calculate arm rates or assert causal lift.

Full analysis needs CODEX A to provide either optional bundle.comparison_results, keyed by comparison ID and arm with deterministic primary/secondary MetricResult values, source IDs, counts/denominators, and statuses, or a pure calculate_comparison_metrics(bundle, comparison_id) function. Preserve all raw audit strings and report-level IDs.

## Additional CODEX A integration requirements

1. Base decision_metrics_json must contain backend metrics for every candidate ad/scope the model may consider, with supporting evidence references. The model will not calculate rates, costs, or budget arithmetic.
2. Comparison arm metrics must be supplied with both primary and secondary status and source IDs. The AI classifier only interprets validity and movement.
3. If assignment/audit text is ambiguous, provide machine-readable validity flags while retaining raw notes.
4. Supply optional per-delivery video bounds in bundle.video_windows, keyed by delivery_id and containing start/end seconds or milliseconds. Without them, the helper inspects the full source clip and reports those bounds.
5. Provide a deterministic test quote/feasibility interface for both-arm media cost, fees, rollout residual, reporting timing, fits_budget, and fits_deadline. The comparison layer formats these values and does not recompute them.
6. To permit allocation edits, validate_plan(bundle, candidate) must return valid=true plus normalized_plan containing the complete resulting plan. A boolean-only validator response causes the proposal to be rejected.
7. Confirm media paths/language fields in the bundle and stable source IDs.

## Evaluation, dependencies, and limitations

The reasoning evaluator checks required fields/array shapes, objective and secondary metric labels, known citations/ad/comparison IDs, eligible scope identity, and evidence dates beyond as_of. The independent prompt reviews evidence grounding, creative support, causal claims, peer comparability, pending evidence, test usefulness, and rationale/allocation consistency. Hard budgets and numerical reconciliation remain CODEX A’s validator responsibility. A model review is not a substitute for numerical or human review.

Core dependencies: Python 3.14 standard library. Optional local media dependencies: Pillow for resizing and FFmpeg binaries ffmpeg/ffprobe for MP4 probing and frame extraction. No shared dependency manifest was modified. Report Pillow and FFmpeg as optional requirements to CODEX A for final packaging.

Run offline tests from repository root in PowerShell:

    $env:PYTHONPATH = (Join-Path (Get-Location) 'code')
    $env:PYTHONDONTWRITEBYTECODE = '1'
    python -m unittest discover -s code/tests/intelligence -p 'test_*.py' -v

No worked sample answers or case-specific outputs are included in production prompts. There is no live API validation; provider tool-call dialect and JSON-mode compatibility require a later bounded, authorized benchmark. Language detection is not automatic; compare ad-copy language with the audience-language setting. Numerical arm aggregation, optimizer integration, cost/deadline estimation, and hard constraints must be completed by CODEX A before full-plan integration.

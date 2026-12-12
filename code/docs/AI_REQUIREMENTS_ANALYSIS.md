# AI, Marketing, Media, and Evaluation Requirements Analysis

**Round:** 01 ? marketing, media, and AI requirements investigation
**Checkout:** `C:\Project\Other\Marketing-Agent-B`, local `main`
**Scope:** Investigation and proposed interfaces only. This document does not implement the agent or numerical engine. Counts below come from the supplied kickoff inputs; keyword-intent counts are explicitly heuristic and overlapping.

## 1. Request taxonomy

The scored file contains 500 requests across 30 campaigns. The objective field is mutually exclusive and gives the clearest exact partition:

| Objective | Scored requests | Meaning for the decision |
| --- | ---: | --- |
| `cost_per_outcome` | 418 | Prefer lower cost for the request's exact qualifying outcome, subject to the secondary constraint. |
| `net_value` | 52 | Maximize signed contribution after the request's specified value/cost treatment; compare the requested net measure rather than generic conversion volume. |
| `max_confirmed_outcomes` | 30 | Maximize eligible confirmed outcomes, subject to caps and any risk limit. |

Every scored request includes a secondary metric, operator, and limit: 490 use `<=`, while 10 use `>=`. The metric names are campaign-specific, including returns, delivery failures, cancellations, eligibility rejection, uninstall, fulfillment timing, and quality/pass rates. The 37 worked requests contain 34 cost-per-outcome, two net-value, and one max-confirmed-outcomes request; 33 use an upper-bound secondary operator and four a lower-bound operator.

Additional request motifs overlap. These counts are lexical flags over the request text, not mutually exclusive classifications or a model of difficulty:

| Request motif | Count | Detection rule / interpretation |
| --- | ---: | --- |
| Creative, copy, opening, edit, framing, caption, message, video, or image mentioned | 271 | Contains at least one creative-related term. |
| Completed-test or causal-credit wording | 134 | Mentions a completed/finished test, assignment audit, causality, or credit for an edit/opening/creative. |
| Explicit future-test / experiment language | 115 | Includes phrases such as propose, follow-up, experiment, testable, or a test design. The broader word `test` appears in 157 requests. |
| Peer, benchmark, prior campaign, or reference extract | 57 | Requests an explicit benchmark comparability judgment. |
| Pending / unsettled / tomorrow / unfinished / latest-cohort wording | 23 | Literal evidence of timing uncertainty; this is not the full count of cases whose source rows need cutoff filtering. |
| Booking, date, deadline, or timing language | 165 | Requires a plan tied to booking or result timing. |
| Signed quote/limits, indivisible blocks, capacity, top-up, shortfall, or per-arm budget language | 61 | Requires extra spend constraints beyond simple budget splitting. |
| Geographic or placement language (`where`, `market`, `city`, `region`, etc.) | 256 | Requests a placement choice; multi-placement allocation is common. |

Common campaign-planning work is therefore not just selecting the lowest historic CPA. Requests ask for a budget split across eligible market/audience/placement scopes, leaving unsupported spend unallocated; respecting scope, ad, inventory, and indivisible-block limits; translating report counts to the stated outcome; and explicitly protecting the secondary metric. Some ask which specific booking can absorb another dollar, a top-up order, an expected-value or capacity calculation, an explicit result threshold, or a decision by a booking/deadline date.

Representative complex patterns include:

- **Case 36:** net contribution from retained units with signed per-unit values, alongside a service-rate limit.
- **Case 50:** reserve supported rollout first, price a two-arm creative test from a signed quote, and determine if reporting can finish by a named date.
- **Case 52:** reconcile an assignment audit, paid/rejected receipts, isolate what can be credited to an opening-line edit, and respect signed artwork clearance.
- **Case 55:** allow a follow-up test only if the current cohort has a settled zero count.
- **Cases 293 and 442:** choose between fixed booking options and expected outcomes; the option blocks are not arbitrary divisible amounts.
- **Case 189:** explicitly asks to use a latest published snapshot while reconciliation is pending; the plan still needs to expose the pending status and must obey the official `as_of` evidence rule.

Cases with incomplete evidence should be discovered from report publication and settlement fields at runtime, not only from words such as ?pending? in the question. The request may ask what a not-yet-settled result would need to show, but that future result cannot support today's funded allocation.

## 2. Output contract and responsibility split

The required CSV header, in exact order, is:

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

There must be one data record per scored request, keyed by its `case_id`. Each `_json` cell must parse to an array of objects; empty arrays are `[]`. Use JSON `null` for pending/undefined values and numeric `0` only for measured zero. CSV quoting must preserve valid compact single-line JSON. The release file is UTF-8 with LF endings. The blank `dataset/output.csv` is only a template; the generated deliverable belongs at repository root.

The field guide establishes these object shapes and semantics:

- **`allocations_json`:** `ad_variant_id` (string), nested `scope.scope_id` (string), and `allocation_usd` (number). Every placement must be eligible and within applicable budget, scope, ad, fulfillment/inventory, and fixed-block limits.
- **`unallocated_budget_usd`:** numeric remainder after rollout allocations only. Proposed test spend does not reduce this value.
- **`decision_metrics_json`:** candidate/ad-scope records with `primary` and `secondary` objects. Each metric carries `name`, `value`, `unit`, and `status`; secondary additionally has `operator`, `limit`, and `meets_limit` (`true`, `false`, or `null`). Supported statuses include `confirmed`, `pending`, `unavailable`, `partial_window`, and `projected`. Preserve underlying counts and denominators in explanations/comparison findings where necessary to audit a rate.
- **`creative_recommendations_json`:** `ad_variant_id` (or `null` for a new concept), `element`, `proposed_change`, and a `reference` when an exact line, image detail, or video time range supports the idea. Cite that creative evidence in `evidence_refs_json`.
- **`comparisons_json`:** `status`, `comparison_id`, `arms`, `varied`, and `held_fixed`, with `finding` for analyzed tests or `decision_rule` for proposed tests. All three design lists are arrays of strings. Completed comparisons should identify arm/delivery scope and report both primary and secondary results, settled/pending status, and relevant counts. If the request supplies test pricing, include two-arm and one-time costs, budget left after rollout, and `fits_budget`; include `fits_deadline` only when a result date is requested, with delivery/reporting time accounted for.
- **`evidence_refs_json`:** array entries with `source_id` and a concise `detail` describing what the source supports. IDs should remain the IDs emitted by retrieval tools (report, delivery, scope, comparison, ad/creative, or request records), not invented aliases.
- **`rationale`:** short text connecting the chosen plan to the objective, evidence/cutoff, budget, and secondary limit.

The sample output has 37 rows. All 37 have decision metrics and evidence references; seven have nonempty creative recommendation arrays and seven have nonempty comparison arrays. These examples establish that optional narrative objects can be empty when the request/evidence does not call for them; they do not relax the requirement to provide the decision and evidence fields.

### Deterministic versus model-produced information

The backend should own identity, joins, cutoff filtering, eligibility, report status, arithmetic, source IDs, unit conversions, feasibility, and all hard constraints. This includes objective/secondary metrics, arm aggregation, spend/capacity calculations, and the final allocation feasibility check. The model should not calculate counts, rates, CPA, net contribution, or available budget from raw rows when deterministic functions can supply those values.

The model is useful for interpreting the natural-language request, selecting which supplied evidence matters, describing supported creative observations, distinguishing an isolated effect from a full-ad comparison, drafting a controlled future test and decision rule, and writing a compact evidence-grounded rationale. It may suggest a preference among feasible candidates, but a deterministic allocator/validator must prevent an LLM response from funding an ineligible scope, violating a limit, exceeding budget, or treating a pending result as settled. Validate all generated objects against a strict schema and the retrieved evidence package before writing the CSV.

## 3. Media inventory and creative analysis

The catalog contains 221 ad records: 207 campaign ads and 14 peer ads. Of these, 213 records have a media path. Splitting newline-delimited carousel paths yields 240 path references to 88 unique media files; all 88 referenced paths were found locally. Six creative records reference multiple image files. Eight catalog records have no media path. Creative records also carry ad copy, CTA, campaign/source, and brand fields, so visual content must be interpreted together with the actual served copy/CTA and delivery scope.

| Format | Files | Total bytes | Approximate size |
| --- | ---: | ---: | ---: |
| JPEG | 60 | 2,127,028 | 2.03 MiB |
| MP4 | 28 | 21,285,740 | 20.30 MiB |
| **Total** | **88** | **23,412,768** | **22.33 MiB** |

MP4 container headers expose durations from approximately 6.016 to 53.939 seconds. They were read from the file metadata; the whole video library was not visually reviewed. The video segment database has 594 records across 270 delivery IDs, with segment bounds from 0 to 35,800 ms. Segment engagement is useful for choosing a candidate opening or cut, but it is not qualifying-outcome evidence and should not alone justify funding a creative edit.

Representative visual inspection completed for this investigation:

- The Target holiday assortment still (`media/target/apple-holiday-assortment-1332346628909092.jpg`) shows the copy ?Give the gift of whoa!? above three phones and two product panels (tablet/keyboard and tracker). This verifies the image content; it does not establish performance or which product drove an outcome.
- The Starbucks scheduled-pickup video (`media/starbucks/scheduled-pickup-1094349916323568.mp4`) is 10.005 seconds, 360?640, 30 fps, with an audio track. I sampled frames only, so I make no claim about its soundtrack. The inspected frames show a customer holding a drink at 0.0 s, ?Coffee break? We?ve got you.? at 1.67 s, ?Order ahead in the app? with a phone at 3.33 s, a pickup-time selector at 5.0?6.67 s, and ?Download the app and join? at 8.33 s. This illustrates why a proposed opening edit needs a timestamp and why delivery segment metrics should be linked to the original-video timeline.

Use text parsing for ad copy, CTA, language, offer, and version differences. Use image understanding when a visible product, crop, safety cue, background, subject, or text treatment could affect a decision. Use sparse video frame sampling for overall sequence, then inspect a denser interval around a proposed edit; use direct video/audio understanding only when motion, narration, sound, or an exact transition matters and the supported API can actually interpret that modality. Resolve all media through `media_path`, preserve carousel order, and cache analysis by content hash, model/version, sampling settings, and language. Do not infer demographic effects from a creative image. For language tests, compare both the ad-copy language and the audience language setting.

## 4. Completed and proposed A/B comparisons

The comparison database contains 210 delivery-arm rows across 98 distinct comparison IDs. A comparison ID may span more than two deliveries; reconstruct arms and aggregate only where the assignment design and qualifying measurement support pooling. Use completed comparisons only when reported and relevant outcome evidence are available by the request's `as_of`. Link each delivery through its own ad/scope and outcome/secondary records. Compare the requested qualifying outcome and the protected metric, not clicks, installs, starts, or a dashboard proxy unless the brief explicitly defines that as success.

A valid creative A/B comparison should establish that the audience was eligible before assignment, arms were mutually exclusive and randomized or otherwise credibly matched, the placement and delivery window are comparable, outcome definitions and settlement windows match, and any pooled delivery records retain assignment integrity. To attribute an effect to one element, hold audience, placement, offer, CTA, and other creative elements fixed and verify the actual served ad/copy/media. If several elements change, the result can support a full-ad comparison, not a single-element causal statement. Differences in CTA, copy language, advertised destination/PDF edition, imagery, or exposure cohort can confound the purported creative effect.

The supplied audit text contains explicit contamination and data-quality examples that an evaluator should catch before accepting arm-level claims:

- `ab-test_219` describes automatic audience expansion into a general Seattle install pool after the assigned treatment block.
- `ab-test_541` describes an unlinked retry roster of returning workspaces, not the eligible first-install assignment roster.
- `ab-test_596` describes legacy household mapping, repeat exposure, and unresolved overlap.
- `ab-test_52` describes a supplemental open QR batch containing repeat shoppers from the assigned panel.
- `ab-test_58` says the verified-publisher outcome check remains open, including migrated draft IDs.

These cases should be flagged as contaminated, not silently pooled as clean randomized evidence. Conversely, audit records also describe valid independent post-flight reconciliation and disjoint subjects; use the actual audit for the specific comparison rather than assuming all repeated deliveries are flawed.

The worked Starbucks example (`case_01`) reports both arms of a completed Boston video-versus-text test, then proposes a Seattle opening-shot test because Seattle evidence is still pending. The proposed design changes the opening scene and holds audience, copy, CTA, offer, and placement fixed; its decision rule checks fulfilled orders and seven-day uninstalls after settlement. The CHAGEE sample (`case_32`) reports a completed test with multiple changes, so it supports the full creative result but does not isolate cup framing; its follow-up varies cup count only. Other samples demonstrate that today's allocation should use mature evidence even while a later test is proposed. The model should never allow a proposed experiment to rewrite today's evidence-based rollout.

Propose a new comparison only if it can change a future decision. State arms, exactly what changes, what remains fixed, the primary and secondary decision rule, and any minimum sample, cost, reporting delay, or deadline the request supplies. Keep test cost separate from rollout `unallocated_budget_usd`.

## 5. Lightweight AI architecture proposal

1. **Request parser / case orchestrator:** read the row and brief, identify objective, qualifying event, protected metric, `as_of`, decision date, budget, and special instructions. This may use deterministic parsing first and an LLM only for ambiguous natural-language intent; retain the original request in the trace.
2. **Case-scoped evidence tools:** expose only the selected case's brief, scopes, ads/creative metadata, deliveries, outcome and secondary reports visible at cutoff, caps/limits, comparison designs/audits, and relevant video segments. Tools return normalized typed records with stable source IDs and explicit status.
3. **Deterministic analytics and allocation service:** calculate funnel/qualifying metrics, settlement status, per-arm evidence, test cost/timing, constraints, and feasible placements; produce candidate allocations with a complete audit trail. CODEX A owns the underlying schema, numerical methods, and constraints.
4. **Selective creative analyst:** call a text/vision/video-capable API only for creatives relevant to the decision or proposed test. Supply the relevant ad copy/CTA and selected media/time ranges, not the entire asset library. Return short observations tied to exact lines/details/timestamps and a confidence/unknown state.
5. **Evidence-grounded decision composer:** provide the LLM a compact bundle containing request/brief, feasible candidates, deterministic metrics/statuses, valid completed comparisons, audit caveats, and verified creative observations. Request a schema-constrained response for comparison interpretation, creative recommendations, decision rule, and rationale. Do not ask it to invent source IDs or recompute numeric metrics.
6. **Independent validator and writer:** schema-validate JSON, verify all cited IDs are in the case bundle, check cited media/time ranges, and call deterministic budget/eligibility/limit checks. Reject or repair invalid prose/structure with bounded retries; never ?repair? a numeric violation by editing the final CSV manually. Serialize exactly one row per request with the required header and LF/UTF-8 encoding.
7. **Run recorder:** record provider/model, prompt and response token counts, call count, cache hits, retries, estimated cost, and case/trace IDs. Keep credentials out of logs and artifacts.

Tool calls should be narrow and typed (case/IDs/date parameters), with no unrestricted model-generated SQL. Prefer JSON-schema-constrained output or function/tool calling where supported. Cache immutable catalog/media analysis separately from case-cutoff report bundles; key report caches by input snapshot and cutoff, and key media caches by asset hash plus model and sampling settings. Use bounded retries with exponential backoff/jitter for transient transport/rate/server errors; handle malformed structured responses with one schema-directed retry, then deterministic fallback or explicit unavailable status. Do not return a confident creative conclusion when the media/tool failed. No paid model API call was made in this round; no model was trained or fine-tuned.

## 6. Model selection criteria

No provider is selected here. Benchmark candidate APIs on the 37 worked samples plus a stratified set of cutoff/pending, comparison-confound, language, image, and video cases. Score:

- tool/function-call reliability and adherence to strict nested schemas;
- evidence attribution, refusal to invent IDs/metrics, and consistent treatment of unknown/pending evidence;
- reasoning across multi-arm and multi-delivery comparisons, including explicit confounds;
- text/image understanding and video frame/time precision; audio only if needed and supported;
- context-window capacity without sending unnecessary media or full databases;
- input/output token cost, latency, rate limits, batch support, data-retention terms, and regional/privacy fit;
- stable model/version identifiers, reproducibility controls, observability, and fallback behavior.

Prefer a small text model for routine structured synthesis and a more capable multimodal model only for cases where creative content can affect funding or a test. Compare one-model and routed-model approaches on accuracy and total run cost. A final choice requires a measured benchmark and the challenge's actual usage report; it is intentionally unresolved in this phase.

## 7. Evaluation strategy

Use deterministic checks for all 500 scored cases and an independent reasoning review, not an LLM self-grade alone. Include the scored agent traces and one verdict per case in `evaluation/evaluation.md`; tie each verdict to case evidence and failed checks. Include the complete final-run call/token/cost report in `evaluation/usage_report.md`, with model providers/names, calls, input/output/total tokens, per-request averages, total/average estimated cost, and per-model breakdowns.

Recommended evaluation gates:

- **Retrieval and cutoff:** correct case/brief/scope IDs; eligible markets, audience, channel and ad; no post-`as_of` reports; preserve settled, pending, partial-window, unavailable, and true-zero as distinct states.
- **Metric/evidence integrity:** independently recompute or reconcile primary/secondary values and denominators from source rows; ensure qualifying event matches the request; verify pooled deliveries and report definitions; every material factual claim has a source ID in the correct scope.
- **Creative claims:** every cited line/image detail/video timestamp exists in the served asset; do not claim the media proves performance; flag missing assets/tool errors; check copy-language against audience language where relevant.
- **Comparison validity:** reconstruct all delivery records under each arm; inspect assignment, eligibility, overlap, cohort, placement, offer, dates, metric definition, settlement, and exact creative differences; reject confounded pooling or single-element causal claims when multiple fields changed; distinguish completed finding from proposed design.
- **Decision consistency:** selected primary objective is the requested one; allocations respect eligibility, secondary limit/operator, caps, remaining budget, indivisible quote/block, test cost and deadlines; unsupported dollars remain unallocated; rationale agrees with computed metrics and comparison result.
- **Output/package:** exact header/order, 500 unique case IDs with no omissions/extras, valid CSV quoting and JSON arrays/field types, correct `null`/zero semantics, compact JSON, UTF-8/LF. For submission, package runnable code, evaluator, prompts/dependencies/README, traces, per-case verdicts, and usage report in `code.zip`; prepare `output.csv` and `chat_transcript.zip` separately as specified.

Use the 37 sample plans to develop semantic checks, but do not hardcode their case answers. Add targeted adversarial review for named confounds and boundary cases. The evaluator should report retrieval, reasoning, and decision verdicts with reasons and the relevant evidence/trace steps for every case.

## 8. Required backend interfaces from CODEX A

To let the reasoning/creative layer remain separate from data and arithmetic, agree a stable typed interface that provides, at minimum:

- `get_case_bundle(case_id, as_of)`: request/brief, candidate scopes and eligibility, current booking/decision constraints, ads/copy/CTA/media paths, relevant deliveries, and stable IDs.
- Cutoff-aware outcome and secondary evidence per delivery, including event/stage/definition, count and denominator, report/publication and settlement dates, and explicit status (`confirmed`, `pending`, `partial_window`, `unavailable`, or measured zero).
- Deterministic candidate metric and budget/limit results per ad-scope pair, with the raw supporting record IDs/counts and reason for exclusion; do not make the model reconstruct spend or upper/lower limit math.
- Comparison bundles grouped by `comparison_id` and arm with all linked deliveries, assignment/audit narratives, changed and held-fixed fields, cutoff-valid primary/secondary results, and a machine-readable validity/caveat status. Keep raw audit text and source IDs available to the evaluator.
- Relevant creative metadata and video-segment records using original-media timestamps, plus a way to map a selected candidate back to the exact media file and served copy version.
- `validate_allocation(case_id, allocations)` and, where applicable, `estimate_test_feasibility(case_id, test, rollout_allocations)`, returning violations, remaining rollout budget, test cost, and deadline feasibility.

Questions to settle with CODEX A before integration: what is the canonical interface/schema for the case bundle; how are ad IDs mapped to the output's `ad_variant_id`; which report statuses and date rules are authoritative; how will distinct zero, pending, partial, and missing be represented; are comparison validity flags calculated or exposed as audit facts only; how are signed indivisible blocks and test fees represented; and what stable source IDs should evidence references use? CODEX A should confirm the scope of its numerical engine so the AI layer does not duplicate or drift from it.

## 9. Risks and unresolved questions

- A superficially good engagement metric may fail the client's actual order/download/verified workflow outcome or the protected secondary rate.
- A completed test can be unusable because of contamination, inconsistent settlement, changes to multiple elements, language mismatch, or incomplete publication/return windows.
- The request text may contain deliberate exceptions or contradictory-sounding directions; preserve source wording and escalate ambiguous semantics instead of guessing. The official `as_of` cutoff remains binding for historical claims.
- Creative inference is easy to overstate: a frame/segment engagement signal is a test hypothesis, not proof of qualifying conversion lift.
- Model-generated numbers, citations, or unrestricted tool queries create audit and budget risk; deterministic validation and case-scoped tools are required.
- Video understanding capability, cost, supported audio input, and privacy terms differ across providers and remain to benchmark. The Starbucks audio track was available, but it was not analyzed.
- Test costs, result dates, audience minimums, and fixed block restrictions may make a proposed test infeasible after rollout; compute these outside the model.
- The actual official submission deadline and live upload slots were not researched in this round because the requested deliverable is technical requirements analysis, not submission preparation.

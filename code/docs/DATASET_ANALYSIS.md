# Dataset and Database Analysis

**Scope:** Round 01 investigation only. This document records the supplied
data and challenge contract; it does not implement retrieval, metric, or
optimization code. SQLite files were opened read-only and joined with
`PRAGMA query_only=ON`. No files under `dataset/` were changed.

## 1. Official requirements relevant to the backend

`AGENTS.md`, `problem_statement.md`, `SUBMISSION.md`, and
`dataset/output_json.md` are the controlling sources. The backend must:

- Produce one plan per scored request, using that row's `case_id`,
  `campaign_id`, and `as_of`.
- Ground claims in the correct campaign, eligible scope, delivery, report,
  creative, and comparison records. Use only evidence available by `as_of`.
- Respect the primary objective, secondary operator and limit, request budget,
  scope spend cap, ad-specific spending and fulfillment limits, and test cost
  and timing when present. Leave unsupported spend unallocated.
- Emit the exact eight-column CSV contract. Each `_json` cell is an array of
  objects; use `[]` for an empty array, `null` for pending/undefined values,
  and `0` for a measured zero.
- Later include one evaluator verdict per scored case, scored agent traces, and
  a full-run token/cost report in `code.zip`. The transcript archive must
  contain `log.txt` and `agent-trace.zip`.
- Preserve the participant-facing inputs under `dataset/`; do not hand-edit
  predictions or train a model. Provider choice belongs after benchmarking.

The challenge names three primary objectives but does not establish one
universal accounting formula for every free-form case. The formulas below
separate directly observed conventions from request-specific rules and
assumptions.

## 2. Dataset inventory

### CSV files

| File | Records | Columns / purpose | Findings |
|---|---:|---|---|
| `dataset/marketing_requests.csv` | 500 | `case_id`, `campaign_id`, `question`, `as_of`, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `outcome_value_usd`, `incentive_cost_usd`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct` | Scored requests. Unique case IDs; no exact duplicate rows. Objective counts: 418 `cost_per_outcome`, 52 `net_value`, 30 `max_confirmed_outcomes`. Blank unit-value fields are intentional in many requests. |
| `dataset/sample_marketing_requests.csv` | 37 | Same 13 columns | Worked examples use `case_01`–`case_35`, `case_636`, and `case_637`; all have matching sample scopes. No exact duplicate rows. |
| `dataset/sample_output.csv` | 37 | `case_id`, `allocations_json`, `unallocated_budget_usd`, `decision_metrics_json`, `creative_recommendations_json`, `comparisons_json`, `evidence_refs_json`, `rationale` | One worked plan per sample request. All five JSON columns parsed as arrays of objects and sample case coverage matched exactly. |
| `dataset/output.csv` | 0 | The same eight output columns as `sample_output.csv` | Blank kickoff template; header only. This is not the generated submission file. |

CSV types are not declared in the files. Read IDs, categorical values, and
dates as text; parse USD and percentage fields with `Decimal`, counts as
integers, and dates as ISO dates. Blank `outcome_value_usd` and
`incentive_cost_usd` are missing values, not numeric zero. Across the 500
scored requests, 464 `outcome_value_usd` and 490 `incentive_cost_usd` cells are
blank. The corresponding counts in the 37 sample requests are 35 and 37.

### SQLite files and schemas

SQLite declared types are shown below. SQLite affinity is permissive; the
declared type does not replace runtime null/range checks. All eight databases
have one table each and **no declared foreign keys**. Natural-key relationships
were checked separately.

| File / table | Rows | Primary key and declared columns (`?` = nullable) |
|---|---:|---|
| `case_scopes.sqlite` / `case_scopes` | 1,239 | `scope_id TEXT` PK; `case_id TEXT?`, `country TEXT`, `region TEXT?`, `audience TEXT`, `platform TEXT`, `channel TEXT`, `device TEXT?`, `os TEXT?`, `language TEXT?`, `age_band TEXT?`, `eligible INTEGER?`, `max_spend_usd REAL?` |
| `ads.sqlite` / `ads` | 221 | `ad_id TEXT` PK; `campaign_id TEXT`, `ad_copy TEXT?`, `cta TEXT?`, `media_path TEXT`, `ad_source TEXT`, `brand TEXT`. Also unique on `(campaign_id, ad_id)`. |
| `delivery_report.sqlite` / `delivery_report` | 2,155 | `delivery_id TEXT` PK; `scope_id TEXT`, `delivery_date TEXT`, `impressions INTEGER`, `clicks INTEGER`, `interactions INTEGER?`, `video_starts INTEGER?`, `spend_usd REAL`, `ad_id TEXT` |
| `outcome_reports.sqlite` / `outcome_reports` | 4,571 | `report_id TEXT` PK; `delivery_id TEXT`, `event TEXT`, `stage TEXT`, `count INTEGER?`, `reported_on TEXT`, `settles_on TEXT?`, `measurement_definition TEXT?`. Also unique on `(delivery_id, event, reported_on)`. |
| `secondary_reports.sqlite` / `secondary_reports` | 2,193 | `report_id TEXT` PK; `delivery_id TEXT`, `metric TEXT`, `numerator INTEGER?`, `denominator INTEGER?`, `window_days INTEGER`, `reported_on TEXT`, `settles_on TEXT?`. Also unique on `(delivery_id, metric, reported_on)`. |
| `ad_limits.sqlite` / `ad_limits` | 792 | `limit_id TEXT` PK; `scope_id TEXT`, `ad_id TEXT`, `max_spend_usd REAL`, `remaining_capacity INTEGER?`, `effective_on TEXT`, `reported_on TEXT`, `reason TEXT` |
| `ab_tests.sqlite` / `ab_tests` | 210 | Composite PK `(comparison_id TEXT, arm_id TEXT, delivery_id TEXT)`; `assignment_method TEXT`, `changed_element TEXT`, `held_fixed TEXT`, `reported_on TEXT` |
| `video_segment_metrics.sqlite` / `video_segment_metrics` | 594 | `segment_report_id TEXT` PK; `delivery_id TEXT`, `segment_start_ms INTEGER`, `segment_end_ms INTEGER`, `playbacks_at_start INTEGER`, `playbacks_at_end INTEGER`, `cta_clicks INTEGER?`, `reported_on TEXT` |

### Other inputs

| Path | Contents |
|---|---|
| `dataset/campaign_briefs/` | 30 campaign briefs. The filename is a brand slug; map `campaign_id` to the campaign-source brand in `ads`, then to its brief. |
| `dataset/media/` | 88 assets: 60 JPGs and 28 MP4s. All referenced asset paths resolve. Eight catalog ads have an empty media path (text-only/no attached asset); six ads list multiple newline-separated assets. |
| `dataset/output_json.md` | Field guide for the five JSON output columns, status values, and comparison formats. |

Campaign-to-brief mapping, derived from campaign-source ads:

| Campaign | Brand / brief |
|---|---|
| `campaign_01` | IKEA / `ikea.md` |
| `campaign_02` | Target / `target.md` |
| `campaign_03` | Starbucks / `starbucks.md` |
| `campaign_04` | Cadbury / `cadbury.md` |
| `campaign_05` | Postman / `postman.md` |
| `campaign_06` | AT&T / `att.md` |
| `campaign_07` | DailyObjects / `dailyobjects.md` |
| `campaign_08` | Apple / `apple.md` |
| `campaign_09` | Samsung / `samsung.md` |
| `campaign_10` | NVIDIA / `nvidia.md` |
| `campaign_11` | Barnes & Noble / `barnes-and-noble.md` |
| `campaign_12` | Ramp / `ramp.md` |
| `campaign_13` | Fanout / `fanout.md` |
| `campaign_14` | DraftKings / `draftkings.md` |
| `campaign_15` | Red Bull / `red-bull.md` |
| `campaign_16` | Amul / `amul.md` |
| `campaign_17` | Renault / `renault.md` |
| `campaign_18` | Amazon / `amazon.md` |
| `campaign_19` | Flipkart / `flipkart.md` |
| `campaign_20` | Nike / `nike.md` |
| `campaign_21` | PUMA / `puma.md` |
| `campaign_22` | CHAGEE / `chagee.md` |
| `campaign_23` | Stripe / `stripe.md` |
| `campaign_24` | Lovable / `lovable.md` |
| `campaign_25` | JBL / `jbl.md` |
| `campaign_26` | Bose / `bose.md` |
| `campaign_27` | Hershey's / `hersheys.md` |
| `campaign_28` | LinkedIn / `linkedin.md` |
| `campaign_29` | Cursor / `cursor.md` |
| `campaign_30` | GitHub / `github.md` |

## 3. Database relationship map

```text
marketing_requests.case_id
  └─ case_scopes.case_id
       ├─ case_scopes.scope_id ─ delivery_report.scope_id
       │                            └─ delivery_report.delivery_id
       │                                 ├─ outcome_reports.delivery_id
       │                                 ├─ secondary_reports.delivery_id
       │                                 ├─ ab_tests.delivery_id
       │                                 └─ video_segment_metrics.delivery_id
       └─ ad_limits.scope_id

marketing_requests.campaign_id ─ ads.campaign_id ─ campaign_briefs/<brand>.md
delivery_report.ad_id ─ ads.ad_id
ad_limits.ad_id ─ ads.ad_id
```

Interpretation and verified coverage:

- `marketing_requests.case_id -> case_scopes.case_id` is one-to-many; all 500
  scored cases have scopes. There are 1–4 scope rows per case. `case_id IS
  NULL` appears on 45 peer-scope rows. Another 128 scope rows belong to the 37
  sample-only case IDs and should not be confused with scored requests.
- `case_scopes.scope_id -> delivery_report.scope_id`; `delivery_report.ad_id ->
  ads.ad_id`. The delivery is the bridge to every performance report and test
  assignment. There were no orphan delivery-scope or delivery-ad references.
- `ads.ad_source` distinguishes 207 campaign ads from 14 peer ads. A campaign
  ad's `campaign_id` maps to the request campaign; checked campaign-source
  deliveries had no campaign mismatch. Do not fund peer ads as client variants.
- `ad_limits` relates a scope and ad, not a request directly. `limit_id` is the
  only declared key: 792 rows represent 424 distinct scope/ad pairs, 194 pairs
  have multiple dated rows, and a pair has at most three rows. Resolve the
  applicable dated limit; do not join all versions as independent caps.
- `ab_tests` has one row per comparison/arm/delivery assignment. Aggregate
  deliveries by `comparison_id` and `arm_id` only after checking assignment
  notes and matching reports through `delivery_id`. The 210 assignments cover
  98 comparisons and exactly two arm IDs per comparison; some arms span
  multiple deliveries.
- All report-to-delivery, A/B-to-delivery, video-to-delivery, and limit-to-scope
  and limit-to-ad joins were checked; no orphan keys were found. These are
  verified natural-key links, not declared SQLite foreign keys.

## 4. Dates, keys, missing values, and quality checks

All date columns are date-only ISO strings (`YYYY-MM-DD`), with no timezone or
time-of-day. Relevant observed ranges:

| Data | Date range |
|---|---|
| Scored requests `as_of` / `decision_deadline` | 2026-01-13–2026-12-20 / 2026-01-17–2026-12-23 |
| Deliveries | 2025-02-18–2026-12-09 |
| Outcome `reported_on` / non-null `settles_on` | 2025-02-19–2026-12-22 / 2026-01-12–2026-12-20 |
| Secondary `reported_on` / non-null `settles_on` | 2025-02-21–2026-12-25 / 2026-01-18–2026-12-23 |
| Ad limits `effective_on` / `reported_on` | 2026-01-08–2026-12-21 / 2026-01-08–2026-12-17 |
| A/B assignments `reported_on` | 2025-07-28–2026-12-17 |
| Video segment `reported_on` | 2026-02-05–2026-12-12 |

The report maxima extend past some request cutoffs. This makes filtering by
each request's date mandatory; using the latest row in the database is future
data leakage.

Nulls and zeroes observed in SQLite:

| Table | Missing values |
|---|---|
| `case_scopes` | `case_id`: 45; `eligible`: 45; `max_spend_usd`: 593; `language`: 2. The 45 null eligibility rows are the null-case peer scopes. |
| `ads` | `ad_copy`: 3; `cta`: 18. Missing copy/CTA needs a fallback to the brief or asset; do not invent it. |
| `delivery_report` | `video_starts`: 1,252 (primarily non-video deliveries); other columns have no nulls. |
| `outcome_reports` | `count`: 62; `settles_on`: 4,509; `measurement_definition`: 4,049. All 62 null counts have a settlement date. There are also 40 explicit zero counts. |
| `secondary_reports` | `numerator`: 77; `settles_on`: 2,116. All 77 null numerators have a settlement date; denominator is populated throughout. There are 95 explicit zero numerators. |
| `ad_limits` | `remaining_capacity`: 774; all rows have `max_spend_usd`. The 18 present capacity values are operational units, not dollars. |
| `ab_tests`, `video_segment_metrics` | No null fields observed. |

Other checks:

- No exact duplicate CSV or SQLite rows were found. Primary and declared unique
  keys are enforced. Outcome snapshots are unique per delivery/event/report
  date; secondary snapshots per delivery/metric/report date.
- Multiple deliveries for one scope/ad occur in 10 scope/ad groups (maximum
  two); treat them as separate flights, not duplicate deliveries. Outcome
  and secondary values can also have up to three dated snapshots per key.
- No negative spend, impressions, clicks, starts, outcomes, or secondary
  counts were found. Clicks do not exceed impressions. Secondary denominators
  are nonzero, numerators do not exceed denominators, and video segment bounds
  and playback counts are internally ordered.
- `eligible` is `1` on 726 scopes and `0` on 468. A null value is unknown, not
  permission to spend. `max_spend_usd` is null on many scopes; null is absence
  of a stated cap, not a zero-dollar cap.
- Eight catalog rows have a blank media path; six ads have newline-separated
  multi-asset paths. All nonblank path entries resolved to the 88 supplied
  assets. Three ads have no copy and 18 have no CTA label.
- `ad_limits.effective_on` is later than `reported_on` on 68 records. A limit
  can be known before it takes effect; choose it according to both knowledge
  cutoff and the proposed flight's effective period.
- `ab_tests.assignment_method` and the varied/held-fixed fields are free-text
  design and audit notes, not controlled enums. Important comparability flags
  include unlinked replay rosters (`ab-test_541`), post-randomization audience
  expansion (`ab-test_219`), unresolved household overlap (`ab-test_596`),
  repeated shoppers without cross-list deduplication (`ab-test_52`), and
  outcome keys that differ from randomized subject keys (`ab-test_58`). Other
  records describe independently reconciled disjoint assignments. Read the
  text before treating a comparison as causal.

## 5. Metrics and calculation rules

### Directly supported by the challenge/data contract

| Metric / rule | Calculation and handling |
|---|---|
| `cost_per_outcome` | For a settled cohort, `sum(spend_usd) / sum(qualifying outcome count)`. Use the request's exact `success_event` and `stage='outcome'`. If confirmed outcomes are zero, cost per outcome is undefined/unavailable; never report zero cost. Worked samples validate media spend divided by confirmed outcomes. |
| `max_confirmed_outcomes` | Compare the confirmed count for the request's qualifying event; larger counts are better, subject to the secondary limit and capacity. Do not substitute clicks, funnel counts, forecasts, or pending counts. |
| Secondary rate/share | `100 * numerator / denominator` for the request's named metric and observation window. Apply the request's exact `<=` or `>=` operator. For pooled comparable deliveries, sum numerators and denominators first; do not average percentages. Keep different windows or populations separate. |
| Funnel diagnostics | Delivery provides impressions, clicks, interactions, and sometimes video starts. CTR can be `clicks / impressions`; later funnel rates require compatible event definitions and denominators. These do not replace the requested qualifying outcome. |
| Video segment engagement | Segment bounds are milliseconds from the linked original video. A drop/CTA rate may be derived only with the reported start/end playback denominator. Segment engagement guides a creative test; qualifying outcomes determine funding. |
| Confirmed zero vs pending | A numeric zero is measured zero. Null outcome count/numerator is pending when a dated settlement is supplied; do not convert it to zero. A zero denominator is unavailable (none found in this release). Follow `output_json.md` status semantics. |

The scored requests use many quality limits: return, cancellation,
substitution, late fulfillment/delivery, eligibility rejection, delivery
failure, no-show, misrouting, verification, and other failure rates. Five
secondary metrics use the positive-share direction `>=` rather than a failure
ceiling: `approved_poster_share_of_qr_entries`,
`correct_practice_org_share_of_workflow_starts`,
`target_company_share_of_booked_demos`,
`intended_audience_share_of_delivered_guides`, and
`first_attempt_assigned_test_link_share`. The operator must come from the
request, not the metric name. The full 33-name scored-request set is:

```text
approved_poster_share_of_qr_entries, coastal_collection_return_rate,
correct_practice_org_share_of_workflow_starts, dealer_no_show_rate,
eligible_air_monarch_iv_return_rate, eligible_case_return_rate,
eligible_fold8_return_rate, eligible_soundgear_clips_return_rate,
failed_guide_delivery_rate, featured_bar_substitution_rate,
first_attempt_assigned_test_link_share, first_exercise_test_failure_rate,
first_order_delivery_failure_rate, first_sandbox_publish_failure_rate,
install_eligibility_rejection_rate, intended_audience_share_of_delivered_guides,
invalid_campaign_code_rate, invalid_estimate_rate, kit_eligibility_rejection_rate,
late_gift_delivery_rate, late_gift_fulfillment_rate, live_mode_misrouting_rate,
number_transfer_failure_rate, paid_pickup_cancellation_rate,
post_publish_verification_failure_rate, qualified_demo_no_show_rate,
rejected_eligible_area_claim_rate, seven_day_uninstall_rate,
stock_related_cancellation_rate, substitution_rate,
target_company_share_of_booked_demos, two_channel_publication_failure_rate,
workflow_verification_failure_rate
```

### Request-specific economics and assumptions

`net_value` requests are not one uniform formula. There are 52 such scored
requests: 36 have `outcome_value_usd`, 10 have `incentive_cost_usd`, and 6 put
signed unit contribution terms in the question text. Read the whole request
and campaign brief. When value is a per-outcome contribution already net of
returns/credits, a supported observed form is:

```text
net contribution = confirmed qualifying outcomes * signed contribution per outcome
                   - observed media spend
```

When the request explicitly supplies a per-order incentive, it says to
subtract it per projected outcome and then subtract the reservation price.
Some requests explicitly require projected whole outcomes using
`floor(reservation price * historical outcomes / historical media spend)`.
These are request-specific forecast instructions, not a license to project
other cases. Do not subtract returns, credits, or incentives twice when signed
contribution already includes them.

The numeric field names alone do not settle all accounting questions. The
official statement does not define a universal treatment of incentives,
returns, or partial windows for `net_value`. If the question/brief does not
resolve it, record the assumption or leave unsupported value unallocated.

### Budget and capacity constraints

- `budget_usd` is the available request-level media budget. Output residual is
  `budget_usd - sum(recommended rollout allocation_usd)`; tests are not
  deducted from this residual. Proposed test cost is reported separately and
  compared to rollout residual, as required by the challenge.
- Fund only a scope with `eligible=1`. Apply `case_scopes.max_spend_usd` when
  present and the relevant `ad_limits.max_spend_usd` cap for that scope/ad.
  A zero cap blocks spend. Filter limit rows by `reported_on <= as_of` and
  consider `effective_on` against the proposed delivery window.
- `remaining_capacity` is a count of local operational units (for example,
  inventory, appointments, or verified responses), not USD. Do not transfer it
  across markets or compare it directly to an allocation amount. Convert it
  into a spend bound only with an explicit supported outcome/spend estimate.
- Enforce all limits simultaneously: request budget, scope cap, ad cap,
  fulfillment capacity, eligibility, and any secondary-rate rule. Unspent
  amounts are allowed and should remain unallocated when evidence is
  insufficient.
- Test estimates must include both arms and any one-time fees when provided;
  check remaining budget and decision deadline plus delivery/reporting time.
  A test proposal does not alter rollout allocations.

## 6. `as_of` and future-data leakage controls

Use the request's date as an inclusive evidence cutoff; all source dates are
date-only, so no finer timestamp or timezone semantics are available.

1. Restrict case-specific evidence to the request's `case_id` scopes; follow
   the scope to deliveries. Do not use null-case peer scopes as client
   placements.
2. Include only deliveries with `delivery_date <= as_of`.
3. For each delivery/event, first restrict outcome snapshots to
   `reported_on <= as_of`, then select the latest available snapshot. Use the
   exact success event and outcome stage. Never sum repeated snapshots.
4. For secondary metrics, similarly select the latest `reported_on <= as_of`
   snapshot for the exact metric and its `window_days`. A future
   `settles_on` means the value is not settled by cutoff; a null numerator with
   a future settlement is pending. If a future report is not yet published,
   it cannot be read to manufacture a pending status or expected date.
5. Select limit revisions that were reported by cutoff and are effective for
   the planned flight. A later-effective limit already reported by cutoff may
   matter to a later flight; document the chosen period.
6. Include A/B assignments and video-segment rows only when their own
   `reported_on <= as_of`; then apply the same cutoff to delivery and outcome
   evidence for each arm.
7. Do not use `decision_deadline` as an evidence cutoff. It is for whether a
   proposed test can finish in time.

Future leakage is possible because outcome reports extend to 2026-12-22,
secondary reports to 2026-12-25, and some settlement/effective dates exceed
request `as_of` values (maximum scored `as_of` is 2026-12-20). Date filtering
must happen in retrieval, before an LLM or optimizer sees the records.

## 7. Manual worked-sample calculations

Calculations below were independently reconstructed from request rows, scope
caps, deliveries, and cutoff-visible report rows. The sample output was used to
understand decision conventions, not to supply arithmetic. Calculations are
rounded for display only.

| Sample | Independent calculation | Plan/budget check |
|---|---|---|
| `case_02` — cost per confirmed kit request | New York `ad_05`: `$52 / 19 = $2.74`; rejection `1/20 = 5%`. Chicago `ad_04`: `$75 / 19 = $3.95`; rejection `1/20 = 5%`. Both pass `<= 8%`. | Scope caps are `$77` each; worked allocations are `$77 + $77`; `$171 - $154 = $17` unallocated. The scope, not a city name or copied count in the question, determines eligibility. |
| `case_03` — maximize confirmed outcomes | Chicago `ad_06`: 15 confirmed net fulfilled units; late fulfillment `1/24 = 4.17%`, meeting `<= 6%`. Maximum tolerated late orders for 24 reviewed units is `floor(24 * .06) = 1`. | Scope cap `$73`; allocation `$73`; `$185 - $73 = $112` unallocated. Higher-volume evidence that fails the service limit is not eligible for funding. |
| `case_11` — positive-share floor | Northeast volume leader `ad_48`: `20/25 = 80%`; its gap to the `92%` floor is 12 percentage points. Fundable Northeast `ad_47`: `$56/15 = $3.73` per download and `15/16 = 93.75%`. West Coast `ad_48`: `$74/16 = $4.625` and `16/17 = 94.12%`. | Worked allocations are `$78` to Northeast `ad_47` and `$66` to West Coast `ad_48`, matching their scope caps; `$200 - $144 = $56` unallocated. The volume leader in the Northeast does not qualify merely because it has the most downloads. |
| `case_12` — net value | With the request's `$26` signed contribution per retained playset order: Northeast `16 * $26 - $73 = $343`; returns `1/17 = 5.88%`. Midwest `15 * $26 - $61 = $329`; returns `1/16 = 6.25%`. Both meet `<= 13%`. | Worked allocations are `$50` Northeast plus `$75` Midwest, using `$125` total; residual `$0`. The two local scope caps are `$89` Northeast and `$75` Midwest. No separate return deduction is needed because the qualifying event already counts retained orders and the question's contribution is signed. |
| `case_13` — pending evidence / no spend | Northeast `ad_57` has 16 demos at `$75`, but no-show rate `5/20 = 25%`, failing `<= 15%`. Northeast `ad_56` has 8 at `$65`; its secondary numerator is null and settles Jan 20, after the Jan 19 cutoff. West Coast scope results also have future-settling secondary reports. | No candidate has settled evidence that clears the limit, so the worked plan commits `$0` and leaves `$200` unallocated. Pending is not a pass or a zero rate. |
| `case_32` — completed A/B and follow-up | At equal `$36` spend, oolong `ad_102` has 18 fulfilled pickups (`$2/outcome`) and cancellations `2/100 = 2%`; matcha `ad_101` has 12 (`$3/outcome`) and `3/100 = 3%`. Both pass `<= 8%`; oolong has six more pickups. | The `$40` plan funds oolong within the `$40` scope cap. The finished test changed both flavor and cup composition, so it cannot establish that cup count alone caused the lift. The proposed follow-up holds oolong flavor and other factors fixed and varies cup count. |

The sample CSV's case IDs matched exactly, and every JSON cell parsed as an
array of objects. Decision-metric status values in the sample were 476
`confirmed` and 64 `pending`; explicit zero and null semantics must remain
distinct.

## 8. Proposed backend interfaces (not implemented)

Use small standard-library modules and typed boundaries. Suggested read-only
repository functions:

```text
load_request(case_id) -> Request
load_brief(campaign_id) -> CampaignBrief
list_scopes(case_id) -> list[Scope]
list_ads(campaign_id, include_peers=False) -> list[Ad]
list_deliveries(scope_id, ad_id=None, as_of=None) -> list[Delivery]
get_outcome_snapshots(delivery_ids, event, as_of) -> list[OutcomeSnapshot]
get_secondary_snapshots(delivery_ids, metric, as_of) -> list[SecondarySnapshot]
get_limits(scope_id, ad_id, as_of, flight_date=None) -> LimitSet
get_comparison_assignments(delivery_ids, as_of) -> list[ComparisonArmDelivery]
get_video_segments(delivery_id, as_of) -> list[VideoSegment]
```

Suggested pure calculation/validation interfaces:

```text
calculate_primary(request, deliveries, outcome_snapshots) -> MetricResult
calculate_secondary(request, secondary_snapshots) -> MetricResult
calculate_net_value(request, confirmed_outcomes, spend) -> NetValueResult
analyze_comparison(request, assignments, arm_metrics) -> ComparisonResult
optimize_allocations(request, eligible_candidates, constraints) -> AllocationPlan
validate_plan(request, plan, evidence_refs) -> ValidationReport
serialize_output_row(request, plan) -> OutputRow
```

Use `dataclasses` for request/scope/ad/delivery/report/limit/evidence/result
contracts; `Decimal` for all money and percentages used in comparisons;
`date` for ISO dates; and explicit status enums/nullable values for confirmed,
pending, unavailable, partial-window, and projected metrics. Keep source IDs
with every derived result. SQL should be parameterized, and latest snapshots
should be selected after cutoff filtering. Cross-file joins can use
read-only SQLite connections/`ATTACH` with query-only mode.

Python 3.14.3 is available in this checkout. CSV, SQLite, JSON, dates,
dataclasses, and Decimal are in the standard library; no third-party package
is needed for this data layer. Avoid adding an agent framework here. Media/API
dependencies should be chosen and benchmarked by the responsible phase.

## 9. Risks and unresolved questions

1. **Net-value semantics:** Confirm CODEX B's parsing of per-unit signed value,
   `outcome_value_usd`, `incentive_cost_usd`, projected whole outcomes, and
   whether the question already nets returns/offer credits. The official
   statement does not define one formula for every request.
2. **Limits with absent values:** Clarify that a null scope cap is treated as
   no stated numeric cap (while still enforcing all other limits), not as zero
   or permission to spend without performance support.
3. **Capacity units and limit revisions:** `remaining_capacity` has a unit
   meaning in free text and is local. Validate how future-effective approvals
   constrain the specific proposed flight; do not subtract a capacity count
   from USD.
4. **Settlement/pooling:** Only combine secondary counts with the same metric,
   population, and observation window. Confirm treatment for any future
   populated-but-not-settled partial snapshot; none was observed in this pack.
5. **Comparison validity:** The `assignment_method` text includes explicit
   overlap and attribution caveats. The evaluator should lower confidence or
   reject causal interpretation where assignment membership and outcome keys
   do not reconcile.
6. **Creative gaps:** Some ads have no copy/CTA or a blank media path. Preserve
   that absence; do not invent creative details. All nonblank asset paths were
   present locally.
7. **Date granularity:** Dates are day-level only. No timezone or intraday
   ordering is represented, so cutoff decisions are inclusive by date and
   should be recorded consistently.
8. **CODEX B integration:** Share the exact natural keys, cutoff rules, unit
   economics examples, blank creative handling, and comparison caveats before
   integrating retrieval or recommendation components. Do not edit CODEX B's
   files from this round.

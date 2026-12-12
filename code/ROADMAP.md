# Project Roadmap

This roadmap follows the December 2026 challenge contract. Official challenge
requirements in `AGENTS.md`, `problem_statement.md`, and `SUBMISSION.md` take
priority over implementation preferences. Participant-facing files under
`dataset/` are inputs and must remain unchanged.

## Round 05 final integration status (2026-12-13)

- Phases 01-04 have verified implementation. Phase 05 has a deterministic
  greedy baseline, supported constraints and sample regression, but not a
  general mixed-integer/global optimizer. Phase 06 has the provider adapter,
  bounded agent and mock-verified orchestration; live provider benchmarking is
  blocked until an authorized provider/model configuration is supplied.
- Phases 07-09 have local media helpers, comparison arm metrics, creative
  eligibility review, an experiment feasibility service, and combined
  mechanical/semantic evaluation. Missing language labels, absent media tools,
  and incomplete explicit test costs/timing remain review states.
- Phase 10 remains green at 37/37 reference allocations and 270/270 comparable
  metric rows. The numerical smoke baseline remains 500/500.
- CODEX B Round 04 commits db07ae4 and d500657 were verified against the ready
  marker and imported locally as 211e90a and 020cd74. CODEX B Round 05 commits
  8e0393e and e692712 were checked against the R05 marker and imported locally
  as dd63841 and 5fac2a8. Overlaps were resolved while preserving A's
  eligibility/repair behavior and B's rollout-feasibility handoff.
- The brief resolver now joins briefs by their explicit campaign ID. This
  removes all 20 prior `brief_mapping` errors without modifying input data. The
  combined evaluator now uses the Round 04 comparison check names.
- Latest regressions pass: 98 tests in the project virtual environment with
  optional Pillow and configured FFmpeg; 37/37 worked
  allocations, 270/270 comparable metric rows, and 500/500 numerical smoke
  cases. The post-R05 offline batch processed 500 cases and wrote 500 traces;
  302 passed both pipeline gates and 198 were rejected with `needs_review`.
  The independent mock reviewer did not consistently return its required
  verdict schema, and eligibility review remains unresolved where source
  language/media labels are absent. The batch made 0 provider calls (3,479
  mock calls; token use unavailable); the evaluation report has 493
  `needs_review` verdicts and 7 passes. It wrote no prediction CSV because the
  batch was incomplete, and is not campaign analysis.
- The earlier 20 `brief_mapping` errors are fixed by joining briefs on their
  explicit campaign IDs; all 500 requests now resolve briefs without that
  error. The comparison evaluator also uses the current Round 04 check names.
- Current `System.IO.DriveInfo` reading reports 14,837,772,288 bytes free on
  C:. Project data and temporary files are on C:.
- The explicit template, JSON guide, and live upload instructions point to
  the starter header. An earlier generic overview listed aliases; no read-only
  local evaluator-schema validator is available. See
  `docs/OUTPUT_SCHEMA_CLARIFICATION.md`; shape checks alone do not prove
  evaluator acceptance.
- No authorized endpoint, API key, model, prices, or spend cap is configured.
  No live pilot or final 500-case run was made. Root `output.csv`, final
  evaluation/usage reports, and submission archives were not generated.
- GitHub visibility could not be verified because Credential Manager had no
  noninteractive credential and outbound access was blocked. No push was made.
  Final trace export remains incomplete while this session is active; the
  R04 candidate trace examined was not attributable to a B-workspace session.

Reproduce combined offline checks with `python -B code\tests\run_all.py`,
`python -B code\main.py --samples`, and `python -B code\main.py --check-all`.
Use `--mock-agent-case-id <case>` only to verify integration wiring. It is not a
live model result. See `docs/BACKEND_HANDOFF.md` for limits and API contracts.

## 01. Project initialization

- **Objectives:** Establish the repository baseline, understand the official
  contract, document the development workflow, and prepare a reproducible
  workspace.
- **Deliverables:** This roadmap; verified repository and runtime inventory;
  local ignores for logs, traces, environments, and generated submission files.
- **Dependencies:** None.
- **Acceptance criteria:** Work remains on `main`; no dataset or starter input is
  changed; the required transcript begins with a session-start record; Python
  and Git availability and starter status are recorded.
- **Verification:** Inspect Git status and commit; inspect the transcript format;
  run the starter entry point and available checks; confirm ignored artifacts
  are not staged.

## 02. Dataset analysis

- **Objectives:** Map campaign requests, briefs, creative catalog, report tables,
  reporting cutoffs, eligibility, and sample-plan conventions.
- **Deliverables:** Dataset inventory, schema notes, data-quality findings, and
  a traceable map from request IDs to evidence sources.
- **Dependencies:** Phase 01.
- **Acceptance criteria:** Every supplied input type is accounted for; the 500
  scored requests and 37 worked samples are distinguished; no input is altered.
- **Verification:** Check row counts and key coverage; inspect SQLite schemas,
  foreign-key-like relationships, media references, and representative sample
  plans.

## 03. Data retrieval tools

- **Objectives:** Provide reliable, cutoff-aware retrieval for briefs, scopes,
  ads, delivery, outcome, secondary metric, limit, comparison, and video-segment
  evidence.
- **Deliverables:** Small Python/SQL retrieval modules with stable interfaces,
  evidence IDs, validation, and clear unavailable/pending handling.
- **Dependencies:** Phase 02.
- **Acceptance criteria:** Queries filter by the requested case and `as_of`,
  preserve source identifiers, and do not leak ineligible or future evidence.
- **Verification:** Exercise representative requests and boundary dates; compare
  returned records to direct SQLite queries; check malformed and empty inputs.

## 04. Performance calculation engine

- **Objectives:** Calculate funnel rates, qualifying outcome cost, secondary
  rates and limits, evidence status, and pooled comparison results correctly.
- **Deliverables:** Deterministic metric functions with explicit denominator,
  window, settlement, and rounding rules.
- **Dependencies:** Phase 03.
- **Acceptance criteria:** Metrics use only eligible evidence available at the
  cutoff; pending, partial, unavailable, and measured-zero values remain
  distinct; calculations can be traced to source reports.
- **Verification:** Check known sample calculations and edge cases such as zero
  denominators, unsettled reports, and multiple deliveries per arm.

## 05. Budget optimization

- **Objectives:** Allocate remaining budget across eligible ad/scope pairs while
  respecting client goals, secondary limits, request budgets, scope caps, ad
  limits, fulfillment capacity, and test feasibility.
- **Deliverables:** A deterministic allocation policy with a rationale and
  explicit handling of unsupported spend.
- **Dependencies:** Phases 02–04.
- **Acceptance criteria:** Allocations are eligible, nonnegative, within all
  applicable limits, reconcile to the request budget, and leave unsupported
  amounts unallocated.
- **Verification:** Check budget arithmetic, limits, boundary values, and
  representative requests against independently calculated constraints.

## 06. AI agent integration

- **Objectives:** Use existing model APIs to interpret requests and evidence,
  produce grounded recommendations, and preserve a reproducible run record.
- **Deliverables:** Provider adapter(s), prompt/configuration templates,
  orchestration path, structured response validation, and usage accounting.
- **Dependencies:** Phases 03–05; provider selection follows benchmarking.
- **Acceptance criteria:** No model is trained; provider and model choice is
  evidence-based; model output cannot bypass deterministic contract and budget
  checks; credentials remain outside source and artifacts.
- **Verification:** Benchmark candidate APIs on a fixed sample; validate schema,
  error handling, retries, token/cost reporting, and reproducibility settings.

## 07. Multimodal creative analysis

- **Objectives:** Inspect relevant copy, images, videos, and timestamped segment
  data when a creative detail could affect funding or a proposed test.
- **Deliverables:** Evidence-linked creative observations and specific edit or
  new-creative briefs.
- **Dependencies:** Phases 02–03 and 06.
- **Acceptance criteria:** Claims identify the exact text, image detail, or
  video timestamp; creative observations are not treated as outcome evidence;
  peer performance is used only for comparable goals, audiences, and windows.
- **Verification:** Review a representative set of image and video cases;
  confirm timestamps and media paths; check that citations support each claim.

## 08. A/B comparison engine

- **Objectives:** Analyze completed comparisons and design useful follow-up
  tests with explicit varied and held-fixed factors, cost, and timing.
- **Deliverables:** Comparison analysis and proposal generation integrated with
  recommendation evidence.
- **Dependencies:** Phases 03–04 and 07.
- **Acceptance criteria:** Completed arms use delivery-linked evidence available
  by `as_of`; conclusions reflect both primary and secondary metrics; proposed
  tests state a decision rule and include requested feasibility estimates.
- **Verification:** Reconstruct supplied comparisons from arm deliveries and
  reports; check test-budget and result-deadline calculations.

## 09. Evaluation workflow

- **Objectives:** Independently review retrieval, reasoning, evidence grounding,
  limits, allocations, comparisons, creative claims, and output completeness.
- **Deliverables:** Evaluator code, one verdict per scored case in
  `evaluation/evaluation.md`, and the run's full token/cost report in
  `evaluation/usage_report.md`.
- **Dependencies:** Phases 03–08.
- **Acceptance criteria:** Evaluation covers all scored cases and reports
  traceable reasons; usage totals match the run that generated `output.csv`.
- **Verification:** Run the evaluator on the complete scored run; reconcile case
  coverage, verdict counts, token totals, and estimated costs.

## 10. Sample testing and improvements

- **Objectives:** Iterate against all 37 worked sample plans and targeted edge
  cases before a scored run.
- **Deliverables:** Recorded sample results, defect fixes, and regression
  checks.
- **Dependencies:** Phases 03–09.
- **Acceptance criteria:** Output follows the contract; known discrepancies are
  explained and resolved or documented; no sample answers are hardcoded.
- **Verification:** Parse CSV and JSON, compare semantics to worked examples,
  check citations and constraints, and rerun regression checks after changes.

## 11. Full dataset execution

- **Objectives:** Generate exactly one plan for each of the 500 scored requests
  through the solution API.
- **Deliverables:** Root `output.csv`, scored agent traces, full-run evaluator
  verdicts, and usage report.
- **Dependencies:** Phases 01–10.
- **Acceptance criteria:** Exact header and case coverage; valid JSON arrays;
  budgets and limits reconcile; evidence respects `as_of`; results are generated
  by the solution without hand-editing predictions.
- **Verification:** Parse the CSV and every JSON cell; check row count and case
  IDs; rerun deterministic checks; reconcile evaluator and usage artifacts.

## 12. Submission and interview preparation

- **Objectives:** Package and review the three challenge artifacts and prepare
  to explain the design and evidence-based decisions.
- **Deliverables:** Fresh `code.zip`, `output.csv`, and `chat_transcript.zip`
  containing `log.txt` and `agent-trace.zip`; concise architecture and
  evaluation notes.
- **Dependencies:** Phases 01–11 and finalized session exports.
- **Acceptance criteria:** Archives contain the required files at the expected
  paths, exclude datasets/secrets/caches/unrelated files, and can be inspected
  or extracted; logs and traces are authentic and redacted as needed.
- **Verification:** List and integrity-check archives; extract to a clean
  directory; verify documented reproduction commands and artifact contents;
  check the live official submission requirements before upload.

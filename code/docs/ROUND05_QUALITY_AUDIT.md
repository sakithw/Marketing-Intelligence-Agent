# Round 05 quality audit and handoff

Audit date: 2026-12-12. CODEX A's `f824668a63d8b908dfa9dad5a755ccaab219b076` checkout and its `.local/round04-mock` outputs were inspected read-only. Corrections were tested in an isolated temporary copy of that code with the current CODEX B intelligence files overlaid. No dataset, A checkout, or scored output was changed.

## Rejected mock cases

The mock rehearsal contains 500 case reports: 480 `needs_review` and 20 `fail`. All 20 failed closed on `evidence_retrieval`. The failure is correct for the bundle the backend actually assembled: its `campaign_11` brief lookup reported zero matching briefs, so evidence-dependent recommendations were not grounded. However, the source brief is present at `dataset/campaign_briefs/barnes-and-noble.md` and is titled Barnes & Noble. A's resolver removes punctuation but preserves the word `and`, making `Barnes & Noble` normalize to `barnesnoble` while the filename normalizes to `barnesandnoble`. This is a general backend lookup defect; the evaluator should continue rejecting a bundle with an error-severity missing-brief warning. Resolve using campaign metadata/ID where available or use a normalization that treats `&` and `and` consistently, then rebuild bundles and rerun.

| Case | `as_of` | Case scopes | Finding |
|---|---|---:|---|
| case_44 | 2026-12-16 | 1 | Missing campaign_11 brief in assembled bundle |
| case_150 | 2026-12-17 | 2 | Missing campaign_11 brief in assembled bundle |
| case_177 | 2026-12-16 | 1 | Missing campaign_11 brief in assembled bundle |
| case_180 | 2026-12-20 | 2 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_183 | 2026-12-19 | 3 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_199 | 2026-12-18 | 2 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_211 | 2026-12-19 | 3 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_222 | 2026-12-19 | 2 | Missing campaign_11 brief; future secondary reports excluded; ineligible-scope context informational |
| case_273 | 2026-12-20 | 3 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_339 | 2026-12-18 | 2 | Missing campaign_11 brief; future outcome reports excluded; ineligible-scope context informational |
| case_407 | 2026-12-18 | 2 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_451 | 2026-12-18 | 2 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_458 | 2026-12-19 | 2 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_472 | 2026-12-17 | 2 | Missing campaign_11 brief in assembled bundle |
| case_557 | 2026-12-17 | 2 | Missing campaign_11 brief in assembled bundle |
| case_559 | 2026-12-16 | 1 | Missing campaign_11 brief; future outcome reports excluded |
| case_569 | 2026-12-16 | 1 | Missing campaign_11 brief in assembled bundle |
| case_577 | 2026-12-20 | 2 | Missing campaign_11 brief; ineligible-scope context is informational |
| case_589 | 2026-12-17 | 2 | Missing campaign_11 brief in assembled bundle |
| case_606 | 2026-12-20 | 3 | Missing campaign_11 brief; ineligible-scope context is informational |

The diagnostics have 20 case files and 21 model attempts because `case_44` was attempted twice. The model response was the same mock-only generic payload each time (empty creative/comparison/evidence arrays and generic rationale); it had no grounded evidence. It did not create the missing-brief warning. The mock does not measure creative quality or reasoning accuracy. All 20 also exposed an integration/reporting name mismatch: A's report looked for B's `comparison_reference_grounded`, while B emitted only `comparison_ids_grounded`. B now emits both checks with the same evidence rule. This fixes the report contract, but does not convert an unsupported recommendation into a pass.

## Verified integration corrections

The pinned A R04 service builder supplies candidate metrics, comparison metrics and validity, delivered video windows, creative eligibility, experiment feasibility, and the plan validator. Tests found and corrected these CODEX B integration gaps:

- Added the `creative_eligibility` service slot to `BackendServices` and added the model-facing `check_creative_eligibility` tool. It calls the deterministic injected service, returns an explicit unavailable state on service failure, and never fabricates compatibility facts.
- Preserved A's `comparison_reference_grounded` report contract as an alias alongside B's existing `comparison_ids_grounded` check.
- Passed the numerical baseline rollout into A's experiment feasibility service so quote facts can account for current allocations and unallocated budget.
- Added model configuration fields `rate_limit_rps` and `repair_limit` required by A's runtime validator and rate/cost wrapper. The repair setting accepts zero, which required parsing it separately from positive-only numeric settings.
- Made `repair_limit=0` actually suppress B's corrective second model call; the configured limit is bounded by the agent's single-repair maximum and has a regression test.

The plan's allocation and decision metrics remain controlled by the deterministic plan and A's normalizer/validator. Supported proposals pass through normalization; fabricated ad/scope allocations are rejected. Comparison arm metrics, audit facts, video windows, and quote facts are taken from injected A services. Unavailable services stay explicit.

## Production video decoder

The test fixture is FFmpeg 4.2.2 from the `imageio-ffmpeg` 0.8.2 Windows package; its executable SHA-256 is `67f43fd32c252d35948c5154486145c73c59e95c57e718c54fe650ff7f25fe48`. It decoded representative supplied MP4s and passed the integration assertions for timestamped JPEG frames, delivered-window restriction, and vision-image encoding. This old fixture is test-only, not a production recommendation.

The official FFmpeg download page lists Windows builds from Gyan.dev and BtbN. As checked on 2026-12-12, Gyan.dev listed release 9.1 (2026-11-20) and a 64-bit static essentials build. Its release ZIP sidecars reported version `9.1` and SHA-256 `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd`. The official page and build page are [ffmpeg.org/download.html](https://ffmpeg.org/download.html) and [gyan.dev/ffmpeg/builds](https://www.gyan.dev/ffmpeg/builds/). Recheck current sidecars at install time.

Suggested Windows setup:

```powershell
$dir = 'C:\tools\ffmpeg'
$archive = Join-Path $env:TEMP 'ffmpeg-9.1-essentials_build.zip'
# Download the release essentials ZIP and its adjacent .sha256 and .ver files
# from Gyan.dev's release builds section.
$actual = (Get-FileHash -Algorithm SHA256 $archive).Hash.ToLowerInvariant()
$expected = ((Get-Content "$archive.sha256" -Raw).Trim() -split '\s+')[0].ToLowerInvariant()
$version = (Get-Content "$archive.ver" -Raw).Trim()
if ($actual -ne $expected -or $expected -ne 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd' -or $version -ne '9.1') { throw 'FFmpeg archive provenance check failed' }
Expand-Archive -LiteralPath $archive -DestinationPath $dir
$ffmpeg = (Get-ChildItem $dir -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
$ffprobe = (Get-ChildItem $dir -Filter ffprobe.exe -Recurse | Select-Object -First 1).FullName
$env:MARKETING_AGENT_FFMPEG = $ffmpeg
$env:MARKETING_AGENT_FFPROBE = $ffprobe
& $ffmpeg -version | Select-Object -First 1
```

This installation was not completed in the audit environment. The attempted download ended at 69,918,393 bytes, was not a valid ZIP, and failed provenance/integrity checks; it was not extracted or executed. The local test fixture remains available for representative decoder checks. Audio has not been analyzed.

## Live model readiness

Only an analytics `POSTHOG_API_KEY` environment variable was detected; no model API key variable was configured. No paid or external model calls were made. There are no live model IDs, latency/token/cost observations, tool reliability figures, or model-routing benchmark results. The existing mock harness remains an offline wiring check and is not a model benchmark.

## Submission audit

The pinned A R04 snapshot has a README, runnable CLI, dependency declaration for optional image libraries, and the required evaluation and usage report paths. It does not include a dedicated ZIP staging/validation implementation. The repository's `SUBMISSION.md` documents clean manual staging and ZIP inspection. At this audit point the available evaluation/usage artifacts are mock-development outputs, not verdicts and actual usage for the eventual scored production run. Before packaging, generate the real scored CSV through the API and produce one evaluator verdict per scored case, the run's usage report, and scored-agent traces. The code archive must contain runnable files at its root without the dataset, credentials, `.git`, local artifacts, or a nested archive. The transcript archive separately contains `log.txt` and `agent-trace.zip` at its root.

## Raw session attribution

The current Round 05 rollout candidate is `C:\Users\LENOVO\.codex\sessions\2026\12\12\rollout-2026-12-12T23-03-50-01a26b51-76a7-7283-9376-0743bba14876.jsonl`. Its session metadata and Round 05 prompt match this work, but its recorded `cwd` is `C:\Project\Other\hackerrank-orchestrate-december26`, not the CODEX B checkout. It is therefore **not verified as a B-checkout trace** and must not be presented as one. The other Round 05 candidate `rollout-2026-12-12T23-21-11-01a26b61-583e-7d93-b705-6d89d28b4e58.jsonl` also records the A checkout. Preserve neither as a B trace unless the challenge coordinator confirms that this session's checkout metadata is expected. After session closure, copy only a trace whose metadata and actual prompts establish the appropriate project, inspect it for secrets/private data, and follow `agent_trace_instructions.md` before packaging. Do not copy a live rollout while it is active.

## Remaining handoff items for CODEX A

1. Fix campaign brief resolution for Barnes & Noble (`campaign_11`) and rerun all affected cases through the backend and evaluator; keep missing-brief rejection fail-closed.
2. Integrate the B fixes in the tested combined snapshot and rerun the complete suite from the canonical workspace.
3. Complete a production-decoder download with matching checksum/version, then retain representative frame/window/encoding checks.
4. Configure an authorized model runtime and spend cap before any live benchmark or full API run.
5. Build/inspect the submission archives only after the actual scored API run and real per-case evaluations, usage report, and trace exports are available.

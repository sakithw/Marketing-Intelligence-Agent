# Round 08 integration and final readiness

## CODEX B handoff

Validated B R07's ordered documentation commits `b393bc1dd43ac41c118d4ef5a1d74b8807bffd9`, `366d0ab8488191425d32b3a5642c5068e0f79690`, and `9d6db4f057f297bc29069e09671a5837edeb1629` against the readiness marker. Imported them to A's local `main` as `1a8ea3b`, `30affc3`, and `83db6ba`. The changes are limited to the R07 audit and interview/reproducibility documentation. The B trace is not attributed to A.

## Fail-closed Gemini capability checks

`FREE_ONLY` no longer fills in implicit `true` values for tool calling, JSON mode, or vision. Preflight requires explicit declarations for the pinned model, and both preflight and the request guard reject absent or false declarations. Tests cover missing declarations, explicit incompatibility, and no network call on rejection. The client also now requires a project ID and an explicit operator confirmation that `GEMINI_API_KEY` belongs to that exact project before any provider request.

The project ID and association confirmation are guard inputs, not evidence of association by themselves. The current process has a Gemini key configured, but the available evidence does not establish that the key belongs to the AI Studio “Default Gemini Project.” The user-provided dashboard screenshot establishes Free tier status for that displayed project only. Do not set the association confirmation until the key is independently matched to that project.

## Quotas and live pilot

No project-specific RPM, TPM, or RPD values were supplied or verifiable in the environment. They remain unknown; do not infer them from generic limits. Live provider calls are therefore blocked, and no Gemini pilot or scored AI predictions were run. Provider call count and token usage for this turn are zero; spend is `$0` because no request was made. This is not a claim of verified zero billing for a request.

## Offline verification

The expected offline checks are:

- `python -B code\tests\run_all.py`
- `python -B code\main.py --samples`
- `python -B code\main.py --check-all`

The first full-suite rerun exposed one stale integration fixture missing the new explicit project-association guard inputs. That fixture was updated. Final reruns passed: 111 tests with 3 optional Pillow/FFmpeg skips; 37/37 worked allocation matches and 270/270 metric rows; and 500/500 numerical cases.

The post-change campaign_11 bundle check passed all 20 cases and resolved each to campaign_11 with nonempty brief evidence.

## Submission status and blockers

No provider predictions, independent verdicts for scored AI cases, or authentic scored traces exist for this run. Do not generate `output.csv`, `code.zip`, or `chat_transcript.zip` as placeholders. No submission was uploaded. Complete a bounded pilot only after the exact key/project association and actual project RPM, TPM, and RPD limits are verified and configured; proceed to a larger run only if that pilot and independent evaluator pass.

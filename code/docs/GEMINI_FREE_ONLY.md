# Gemini Free Tier runtime

The existing OpenAI-compatible `ModelClient` supports an opt-in `FREE_ONLY`
mode. It pins every task to `gemini-3.8-flash`, uses Google's OpenAI-compatible
chat completions endpoint, reads the credential from `GEMINI_API_KEY`, rejects
fallbacks and rejects nonzero price overrides before sending a request. The
agent's normal tool and evaluator workflow remains unchanged.

In `FREE_ONLY`, tool calling, JSON mode, and vision support must each be
explicitly declared `true` for the pinned model in
`MARKETING_AGENT_MODEL_CAPABILITIES`. Missing declarations and explicit false
values fail preflight and the client guard; public capability documentation or
configuration does not replace the account-specific bounded pilot.

## Eligibility gate

Google documents Gemini 3.8 Flash with free input/output pricing in its Free
Tier, but also lists paid pricing for the same model. The account's active
project tier and quota are not discoverable from public model metadata. Before
any real request, confirm in Google AI Studio that the key's project is on the
Free tier and that its current quota permits the request. Then set
`MARKETING_AGENT_FREE_TIER_CONFIRMED=true`. The runtime refuses the request
without this explicit assertion. Set a positive
`MARKETING_AGENT_RATE_LIMIT_RPS` no higher than the limit shown for that
project and `MARKETING_AGENT_MAX_DAILY_REQUESTS` to a conservative ceiling
within the remaining project quota. The client applies the RPS limit to each
provider attempt, including retries, and stops when the configured attempt
ceiling is reached. This in-process ceiling does not discover use by other
processes or keys; confirm remaining quota in AI Studio before the run. Keep
billing disabled. Avoid paid-only grounding features.

Set `MARKETING_AGENT_MAX_INPUT_TOKENS_PER_MINUTE` to the project's current
input TPM limit. The client reserves UTF-8 prompt/tool payload bytes as a
conservative token upper bound in a rolling 60-second local window, including retries. This
can pause or reject an oversized request conservatively; it is not a shared
project quota meter and cannot see other processes' usage.

Free Tier data handling differs from paid service: Google states that Free Tier
content may be used to improve its products. Do not send sensitive or
confidential customer information.

## PowerShell setup and one-case pilot

Keep the key in the current process environment (for example, provided by the
local secret manager); never paste it into source, logs, command arguments, or
this document. The following does not print the key. The command uses this
session's pricing verification date. Set the request rate to the project's
currently verified Free Tier limit first; the command refuses to proceed if
it is unset:

```powershell
if (-not $env:GEMINI_API_KEY) { throw 'GEMINI_API_KEY is not set in this PowerShell process.' }
$env:MARKETING_AGENT_FREE_ONLY = 'true'
$env:MARKETING_AGENT_FREE_TIER_CONFIRMED = 'true'
$env:MARKETING_AGENT_MODEL_PRICES_SOURCE = 'https://ai.google.dev/gemini-api/docs/pricing'
$env:MARKETING_AGENT_MODEL_PRICES_AS_OF = '2026-12-13'
$env:MARKETING_AGENT_MAX_COST_USD = '0.00'
if (-not $env:MARKETING_AGENT_RATE_LIMIT_RPS) { throw 'Set MARKETING_AGENT_RATE_LIMIT_RPS to the current project-verified Free Tier limit first.' }
if (-not $env:MARKETING_AGENT_MAX_DAILY_REQUESTS) { throw 'Set MARKETING_AGENT_MAX_DAILY_REQUESTS to a conservative ceiling within the verified remaining project quota first.' }
if (-not $env:MARKETING_AGENT_MAX_INPUT_TOKENS_PER_MINUTE) { throw 'Set MARKETING_AGENT_MAX_INPUT_TOKENS_PER_MINUTE to the current project/model input TPM limit first.' }
python -B code\main.py --validate-config
if ($LASTEXITCODE -ne 0) { throw 'Runtime preflight failed; no live test was started.' }
python -B code\main.py --agent-case-id case_01 --report-dir .local\gemini-free-pilot --max-run-cost-usd 0
```

The first command is offline and must report `valid: true`. The second uses
the existing agent, numerical validator and independent evaluator on one
representative case. Its reports and traces belong under `.local/`; do not
commit them. Review the case result and usage report before any larger run.

## Usage discrepancy handling

The adapter retains the provider's `prompt_tokens`, `completion_tokens`, and
`total_tokens` independently. It reports `reported_token_delta` as
`total_tokens - prompt_tokens - completion_tokens`; `unaccounted_tokens` is
the remaining unexplained difference after any explicitly reported reasoning
tokens. Thus `12 + 7` with `total_tokens=93` records a delta of 74 and marks 74
as unexplained unless the response includes a matching 74 reasoning tokens.
An unexplained difference makes paid-model estimated cost unknown, so the
cost guard uses its conservative reservation. In FREE_ONLY mode the client
does not label a configured zero-price assumption as estimated or actual
billing cost; it reports the cost basis as a configured Free Tier assumption
and leaves actual billing cost unavailable. Token counts are still recorded
without alteration. Do not infer the cause from aggregate counts alone; retain
a redacted response fixture if investigating an actual response. The adapter
never stores authorization headers or keys.

## Sources

- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Gemini 3.8 Flash model](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash)
- [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)

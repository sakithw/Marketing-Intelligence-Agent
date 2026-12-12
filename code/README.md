# Marketing Intelligence Agent

This directory contains the challenge implementation. Core retrieval, SQLite
queries, calculations, planning, validation, orchestration, and batch execution
use Python's standard library. The provider adapter is configured from the
environment; no credentials belong in source files or committed `.env` files.

## Setup and offline checks

From the repository root, Python 3.14 is supported:

```powershell
python -B code\tests\run_all.py
python -B code\main.py --samples
python -B code\main.py --check-all
python -B code\main.py --mock-agent-case-id case_01
```

The mock command verifies wiring only. Its evaluator response is deliberately
`needs_review`, so the case is rejected and the command exits 2; it never
fabricates a passing verdict or produces scored output. For optional image
decode and resize support, create an isolated environment and install
`code/requirements-media.txt`. Video frame extraction requires externally
installed `ffmpeg` and `ffprobe`; both were unavailable in the verified
development environment.

## Windows runtime configuration

The client uses an OpenAI-compatible chat completions endpoint. Configure the
endpoint, model names, capabilities, provider-sourced prices, limits, and
secret environment variable in the current PowerShell process. Do not paste
secrets into this file or a committed `.env`:

```powershell
$env:MARKETING_AGENT_API_BASE_URL = 'https://<provider-or-gateway>/v1'
$env:MARKETING_AGENT_API_KEY_ENV = 'MARKETING_AGENT_API_KEY'
$secure = Read-Host 'Runtime API key' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $env:MARKETING_AGENT_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$env:MARKETING_AGENT_TEXT_MODEL = '<text-model-id>'
$env:MARKETING_AGENT_VISION_MODEL = '<vision-model-id>'
$env:MARKETING_AGENT_REASONING_MODEL = '<optional-stronger-reasoning-model-id>'
$env:MARKETING_AGENT_FALLBACK_MODEL = '<optional-fallback-model-id>'
$env:MARKETING_AGENT_MODEL_CAPABILITIES = '{"<model-id>":{"tools":true,"json_mode":true,"vision":true}}'
$env:MARKETING_AGENT_MODEL_PRICES = Read-Host 'Provider input/output USD per-million prices as JSON'
$env:MARKETING_AGENT_MODEL_PRICES_SOURCE = Read-Host 'Pricing source URL or document name'
$env:MARKETING_AGENT_MODEL_PRICES_AS_OF = Read-Host 'Pricing date in YYYY-MM-DD'
$env:MARKETING_AGENT_MAX_COST_USD = Read-Host 'Explicit maximum total run cost in USD'
$env:MARKETING_AGENT_TIMEOUT_SECONDS = '45'
$env:MARKETING_AGENT_MAX_CONCURRENCY = '2'
$env:MARKETING_AGENT_RATE_LIMIT_RPS = '1'
$env:MARKETING_AGENT_MAX_TOKENS = '1800'
$env:MARKETING_AGENT_RETRY_LIMIT = '2'
$env:MARKETING_AGENT_REPAIR_LIMIT = '1'
python -B code\main.py --validate-config
```

Use actual values from the chosen provider's current documentation and an
authorized budget. Validation is local only: it checks required settings and
prices without probing the endpoint or making model calls. It does not prove
that a model supports the advertised capabilities; benchmark that before use.

## API runs

Configure a provider using the variables and model settings documented in
`AI_SUBSYSTEM_IMPLEMENTATION.md`. Live calls require an explicitly authorized
provider configuration. Use selected-case mode and a separate development
output/checkpoint path before considering a full run. The CLI refuses to
overwrite the kickoff `dataset/output.csv` template or generate root
`output.csv` through a development command.

For the constrained Gemini Free Tier configuration and one-case live pilot,
see `docs/GEMINI_FREE_ONLY.md`. A live request is blocked unless the project is
explicitly confirmed as Free tier and its project-specific request rate is set.

See `docs/BACKEND_HANDOFF.md` and `docs/INTEGRATION_HANDOFF.md` for the data
contracts, evaluators, batch recovery behavior, known limitations, and current
official output-contract discrepancy.

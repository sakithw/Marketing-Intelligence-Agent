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

The mock command verifies wiring only. It does not produce a genuine model
analysis. For optional image decode and resize support, create an isolated
environment and install `code/requirements-media.txt`. Video frame extraction
requires externally installed `ffmpeg` and `ffprobe`; both were unavailable in
the verified development environment.

## API runs

Configure a provider using the variables and model settings documented in
`AI_SUBSYSTEM_IMPLEMENTATION.md`. Live calls require an explicitly authorized
provider configuration. Use selected-case mode and a separate development
output/checkpoint path before considering a full run. The CLI refuses to
overwrite the kickoff `dataset/output.csv` template or generate root
`output.csv` through a development command.

See `docs/BACKEND_HANDOFF.md` and `docs/INTEGRATION_HANDOFF.md` for the data
contracts, evaluators, batch recovery behavior, known limitations, and current
official output-contract discrepancy.

"""Preliminary numerical-only development runner.

The eventual agent will integrate the reasoning layer. This CLI deliberately
labels current plans as a development baseline and never edits the kickoff
template in dataset/output.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from backend.repository import DatasetError, build_case_bundle
from backend.runtime import GuardedModelClient
from agent.model_client import ModelClient, ModelConfig, MockModelClient, ModelResponse
from contracts.output import OUTPUT_COLUMNS
from evaluation.numerical import validate_plan
from evaluation.pipeline import run_agent_case
from evaluation.batch import run_agent_batch, execution_fingerprint
from evaluation.reporting import write_development_reports
from optimization.optimizer import plan_budget


class OfflineMockAgentClient(MockModelClient):
    """Task-aware wiring fixture that never claims semantic evaluation passed."""

    def __init__(self):
        super().__init__()

    def complete(self, messages, **kwargs):
        self.calls.append({"messages": list(messages), **kwargs})
        task = kwargs.get("task", "text")
        if task == "evaluation":
            value = {"verdict": "needs_review", "checks": [{
                "name": "offline_mock_cannot_evaluate_quality",
                "status": "needs_review",
                "severity": "high",
                "explanation": "A mock response is not an independent semantic evaluation.",
            }]}
        else:
            value = {
                "creative_recommendations_json": [],
                "comparisons_json": [],
                "evidence_refs_json": [],
                "rationale": "Offline mock response; no campaign recommendation was evaluated.",
            }
        return ModelResponse(json.dumps(value, ensure_ascii=False), model="OFFLINE_MOCK")

    def usage_report(self):
        return {
            "calls": len(self.calls), "mock_calls": len(self.calls), "provider_calls": 0,
            "requests": len(self.requests), "input_tokens": None, "output_tokens": None,
            "total_tokens": None, "estimated_cost_usd": None,
            "note": "Offline mock; token usage is unavailable and no provider was called.",
        }


def _read_cases(dataset_dir: Path, samples: bool) -> list[str]:
    name = "sample_marketing_requests.csv" if samples else "marketing_requests.csv"
    path = dataset_dir / name
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        cases = [row["case_id"] for row in csv.DictReader(handle)]
    if len(cases) != len(set(cases)):
        raise DatasetError(f"Duplicate case_id values in {name}")
    return cases


def validate_runtime_config(config: ModelConfig | None = None, *, env=None, max_run_cost_usd: str | None = None) -> dict[str, Any]:
    """Validate live-run settings without making a provider request or printing secrets."""
    values = os.environ if env is None else env
    config = config or ModelConfig.from_env(values)
    errors: list[str] = []
    warnings: list[str] = []
    endpoint = urlsplit(config.base_url)
    if endpoint.scheme not in {"https", "http"} or not endpoint.netloc:
        errors.append("MARKETING_AGENT_API_BASE_URL must be an absolute HTTP(S) endpoint.")
    if endpoint.scheme == "http" and endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}:
        errors.append("Non-local runtime API endpoints must use HTTPS.")
    if not config.model_for("reasoning"):
        errors.append("Set MARKETING_AGENT_TEXT_MODEL or MARKETING_AGENT_REASONING_MODEL.")
    if not config.model_for("image"):
        errors.append("Set MARKETING_AGENT_VISION_MODEL or a text model with verified image capability.")
    if not config.api_key_env or not str(values.get(config.api_key_env, "")).strip():
        errors.append(f"Configured API key variable '{config.api_key_env}' is absent; its value was not read into output.")
    if not math.isfinite(config.timeout_seconds) or config.timeout_seconds <= 0 or config.max_tokens <= 0 or config.max_concurrency <= 0:
        errors.append("Timeout, token limit, and concurrency must all be positive.")
    if config.retry_limit < 0 or config.repair_limit not in (0, 1):
        errors.append("Retry limit must be nonnegative and repair limit must be 0 or 1.")
    if config.rate_limit_rps < 0:
        errors.append("Rate limit must be nonnegative.")
    if not config.free_only:
        errors.append("FREE_ONLY must be enabled for live application calls; paid provider routing is disabled.")
    if config.free_only:
        from agent.model_client import GEMINI_FREE_MODEL, GEMINI_OPENAI_BASE_URL
        if not config.free_tier_confirmed:
            errors.append("FREE_ONLY requires MARKETING_AGENT_FREE_TIER_CONFIRMED=true after confirming the Google AI Studio project is on Free tier; no provider call is allowed otherwise.")
        if not config.gemini_project_id or not config.gemini_key_project_confirmed:
            errors.append("Set MARKETING_AGENT_GEMINI_PROJECT_ID and MARKETING_AGENT_GEMINI_KEY_PROJECT_CONFIRMED=true only after verifying GEMINI_API_KEY belongs to that exact AI Studio project.")
        if config.base_url.rstrip("/") != GEMINI_OPENAI_BASE_URL or config.api_key_env != "GEMINI_API_KEY":
            errors.append("FREE_ONLY allows only the Gemini OpenAI-compatible endpoint and GEMINI_API_KEY.")
        if any(model != GEMINI_FREE_MODEL for model in (config.text_model, config.reasoning_model, config.vision_model)) or config.fallback_model:
            errors.append("FREE_ONLY allows only gemini-3.8-flash for all tasks and requires fallback models to be disabled.")
        if config.rate_limit_rps <= 0:
            errors.append("Set MARKETING_AGENT_RATE_LIMIT_RPS to a positive value within this project's verified Free tier limit.")
        if config.max_daily_requests <= 0:
            errors.append("Set MARKETING_AGENT_MAX_DAILY_REQUESTS to an explicit remaining project-attempt ceiling from the current quota dashboard.")
        if config.max_input_tokens_per_minute <= 0:
            errors.append("Set MARKETING_AGENT_MAX_INPUT_TOKENS_PER_MINUTE to the verified input TPM limit for this project and model.")
    try:
        capability_map = json.loads(values.get("MARKETING_AGENT_MODEL_CAPABILITIES", "{}"))
        if not isinstance(capability_map, dict):
            raise ValueError
    except (TypeError, ValueError):
        capability_map = {}
        errors.append("MARKETING_AGENT_MODEL_CAPABILITIES must be a JSON object keyed by model name.")
    if config.free_only and not capability_map:
        capability_map = dict(config.capabilities)
    if config.free_only and not capability_map:
        errors.append("FREE_ONLY requires explicit MARKETING_AGENT_MODEL_CAPABILITIES declarations for tools, json_mode, and vision.")
    reasoning_model = config.model_for("reasoning")
    vision_model = config.model_for("image")
    if capability_map:
        reasoning_caps = capability_map.get(reasoning_model, {})
        vision_caps = capability_map.get(vision_model, {})
        if not isinstance(reasoning_caps, dict) or not isinstance(vision_caps, dict):
            errors.append("Each model entry in MARKETING_AGENT_MODEL_CAPABILITIES must be a JSON object.")
            reasoning_caps, vision_caps = {}, {}
        if config.free_only and reasoning_caps.get("tools") is not True:
            errors.append("FREE_ONLY requires tools=true for the selected reasoning model.")
        if config.free_only and reasoning_caps.get("json_mode") is not True:
            errors.append("FREE_ONLY requires json_mode=true for the selected reasoning model.")
        if config.free_only and vision_caps.get("vision") is not True:
            errors.append("FREE_ONLY requires vision=true for the selected vision model.")
        if not config.free_only:
            if reasoning_caps.get("tools") is False:
                errors.append("The selected reasoning model is explicitly marked as not supporting tool calls.")
            if vision_caps.get("vision") is False:
                errors.append("The selected vision model is explicitly marked as not supporting image input.")
    else:
        warnings.append("Model capabilities have not been declared or benchmark-verified in configuration.")
    cap_value = max_run_cost_usd if max_run_cost_usd is not None else config.max_cost_usd
    try:
        cost_cap = Decimal(str(cap_value)) if cap_value is not None else None
        if cost_cap is not None and (not cost_cap.is_finite() or cost_cap < 0 or (cost_cap == 0 and not config.free_only)):
            raise InvalidOperation
    except (InvalidOperation, ValueError, TypeError):
        cost_cap = None
        errors.append("Provide a finite USD run cap using --max-run-cost-usd or MARKETING_AGENT_MAX_COST_USD (zero is allowed only in FREE_ONLY mode).")
    if cost_cap is None:
        errors.append("An explicit maximum run cost is required before any live call.")
    selected_models = sorted({name for name in (config.text_model, config.vision_model, config.reasoning_model, config.fallback_model, *(config.model_for(task) for task in ("reasoning", "evaluation", "image"))) if name})
    missing_prices = [name for name in selected_models if name not in config.prices_per_million]
    if missing_prices:
        errors.append("MARKETING_AGENT_MODEL_PRICES needs input/output USD-per-million rates for: " + ", ".join(missing_prices))
    invalid_prices = []
    for name in selected_models:
        rates = config.prices_per_million.get(name)
        try:
            if rates is None or len(rates) != 2 or any(not rate.is_finite() or rate < 0 for rate in rates):
                invalid_prices.append(name)
        except (TypeError, ValueError, AttributeError):
            invalid_prices.append(name)
    if invalid_prices:
        errors.append("Configured model prices must contain finite nonnegative input/output rates for: " + ", ".join(sorted(set(invalid_prices))))
    price_source = str(values.get("MARKETING_AGENT_MODEL_PRICES_SOURCE", "")).strip()
    price_date = str(values.get("MARKETING_AGENT_MODEL_PRICES_AS_OF", "")).strip()
    if not price_source:
        errors.append("Set MARKETING_AGENT_MODEL_PRICES_SOURCE to the provider pricing source URL or document.")
    try:
        date.fromisoformat(price_date)
    except ValueError:
        errors.append("Set MARKETING_AGENT_MODEL_PRICES_AS_OF to the pricing date in YYYY-MM-DD format.")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "api_key_variable": config.api_key_env,
        "api_key_present": bool(values.get(config.api_key_env)),
        "endpoint": config.base_url,
        "models": {"text": config.text_model or None, "reasoning": reasoning_model or None, "vision": vision_model or None, "stronger_reasoning": config.reasoning_model or None, "fallback": config.fallback_model or None},
        "model_capabilities_declared": bool(capability_map),
        "gemini_project_id_configured": bool(config.gemini_project_id),
        "gemini_key_project_confirmed": config.gemini_key_project_confirmed,
        "max_tokens": config.max_tokens,
        "max_concurrency": config.max_concurrency,
        "rate_limit_rps": config.rate_limit_rps,
        "max_daily_requests": config.max_daily_requests or None,
        "max_input_tokens_per_minute": config.max_input_tokens_per_minute or None,
        "timeout_seconds": config.timeout_seconds,
        "retry_limit": config.retry_limit,
        "repair_limit": config.repair_limit,
        "max_run_cost_usd": str(cost_cap) if cost_cap is not None else None,
        "model_prices_source": price_source or None,
        "model_prices_as_of": price_date or None,
        "network_calls_made": 0,
    }


def _serialize_plan(plan: dict[str, Any]) -> dict[str, str]:
    row: dict[str, str] = {}
    for column in OUTPUT_COLUMNS:
        value = plan[column]
        if column.endswith("_json"):
            row[column] = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        elif value is None:
            row[column] = "null"
        elif isinstance(value, (dict, list)):
            raise ValueError(f"Non-JSON field {column} has a nested value")
        else:
            row[column] = str(value)
    return row


def _write_csv(rows: list[dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=output_path.name + ".", suffix=".tmp", dir=output_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            for row in rows:
                writer.writerow(_serialize_plan(row))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, output_path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _sample_reference(dataset_dir: Path) -> dict[str, dict[str, Any]]:
    path = dataset_dir / "sample_output.csv"
    if not path.is_file():
        raise DatasetError(f"Missing worked sample output: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        result = {}
        for row in csv.DictReader(handle):
            result[row["case_id"]] = {
                "allocations": json.loads(row["allocations_json"]),
                "metrics": json.loads(row["decision_metrics_json"]),
            }
    return result


def _sample_allocation_signature(allocations: list[dict[str, Any]]) -> tuple[tuple[str, str, float], ...]:
    return tuple(sorted(
        (str(item["ad_variant_id"]), str(item["scope"]["scope_id"]), round(float(item["allocation_usd"]), 2))
        for item in allocations
    ))


def _sample_metric_matches(actual: list[dict[str, Any]], expected: list[dict[str, Any]]) -> int:
    indexed = {
        (str(item.get("ad_variant_id")), str(item.get("scope", {}).get("scope_id"))): item
        for item in actual
    }
    matches = 0
    for item in expected:
        key = (str(item.get("ad_variant_id")), str(item.get("scope", {}).get("scope_id")))
        observed = indexed.get(key)
        if observed is None:
            continue
        ok = True
        for section in ("primary", "secondary"):
            expected_value = item.get(section, {}).get("value")
            actual_value = observed.get(section, {}).get("value")
            if expected_value is not None and actual_value is not None:
                ok = ok and abs(float(expected_value) - float(actual_value)) <= 0.011
            elif expected_value is not None or actual_value is not None:
                ok = False
        matches += int(ok)
    return matches


def _checkpoint_load(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None or not path.is_file():
        return {}
    completed: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            item = json.loads(line)
            if not isinstance(item, dict) or not isinstance(item.get("case_id"), str) or not isinstance(item.get("plan"), dict):
                raise ValueError(f"Invalid checkpoint record at line {line_number}")
            completed[item["case_id"]] = item["plan"]
    return completed


def _checkpoint_write(path: Path | None, completed: dict[str, dict[str, Any]], order: list[str]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for case_id in order:
            if case_id in completed:
                handle.write(json.dumps({"case_id": case_id, "plan": completed[case_id]}, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def _dataset_path(raw: str, repo_root: Path) -> Path:
    path = Path(raw)
    return path.resolve() if path.is_absolute() else (repo_root / path).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the campaign agent or its explicitly labelled numerical development baseline.")
    parser.add_argument("--dataset-dir", default="dataset", help="Kickoff dataset directory (default: dataset).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case-id", help="Run one scored case and print its plan as JSON.")
    mode.add_argument("--samples", action="store_true", help="Run the 37 worked sample requests.")
    mode.add_argument("--all", action="store_true", help="Run all scored requests; requires --write-baseline and --output.")
    mode.add_argument("--check-all", action="store_true", help="Build, plan, and validate all scored requests without writing a CSV.")
    mode.add_argument("--agent-case-id", help="Run one case through the configured AI agent and both evaluators.")
    mode.add_argument("--mock-agent-case-id", help="Run one case through a mock AI client for offline integration checks.")
    mode.add_argument("--agent-cases", help="Run a comma-separated selection through the configured agent; needs --output.")
    mode.add_argument("--agent-all", action="store_true", help="Run all scored cases through the configured agent; needs --output and runtime credentials.")
    mode.add_argument("--mock-agent-cases", help="Run selected comma-separated cases with mock responses for offline integration checks.")
    mode.add_argument("--validate-config", action="store_true", help="Check live runtime settings without making a network request.")
    parser.add_argument("--output", help="Output path for baseline CSV; never point at dataset/output.csv.")
    parser.add_argument("--write-baseline", action="store_true", help="Explicitly permit writing the numerical-only baseline CSV.")
    parser.add_argument("--checkpoint", help="Optional JSONL checkpoint path for resumable batch runs.")
    parser.add_argument("--workers", type=int, default=1, help="Maximum concurrent case workers for AI batches (default: 1).")
    parser.add_argument("--case-timeout", type=float, default=180.0, help="Per-case timeout in seconds for AI batches.")
    parser.add_argument("--max-run-cost-usd", help="Optional estimated USD spend cap; requires explicit model price configuration.")
    parser.add_argument("--rate-limit-rps", type=float, help="Optional maximum model requests per second.")
    parser.add_argument("--report-dir", help="Optional development evaluation/usage report directory; never a submission report path by default.")
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parent.parent
    dataset_dir = _dataset_path(args.dataset_dir, repo_root)

    try:
        if args.validate_config:
            config = ModelConfig.from_env()
            report = validate_runtime_config(config, max_run_cost_usd=args.max_run_cost_usd)
            print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
            return 0 if report["valid"] else 2

        if args.agent_cases or args.agent_all or args.mock_agent_cases:
            if not args.output:
                parser.error("AI batch execution requires --output with a development output path.")
            output_path = Path(args.output).resolve()
            if output_path.name.casefold() == "output.csv" or output_path == (dataset_dir / "output.csv").resolve():
                parser.error("This round must use a development output path and must not write output.csv.")
            if args.agent_all:
                case_ids = _read_cases(dataset_dir, samples=False)
            else:
                case_ids = [x.strip() for x in (args.agent_cases or args.mock_agent_cases).split(",") if x.strip()]
            if not case_ids or len(case_ids) != len(set(case_ids)):
                parser.error("AI batch case IDs must be nonempty and unique.")
            if args.mock_agent_cases:
                client = OfflineMockAgentClient()
                config = None
            else:
                config = ModelConfig.from_env()
                config_check = validate_runtime_config(config, max_run_cost_usd=args.max_run_cost_usd)
                if not config_check["valid"]:
                    raise ValueError("AI batch unavailable: runtime configuration check failed: " + "; ".join(config_check["errors"]))
                effective_cap = args.max_run_cost_usd if args.max_run_cost_usd is not None else config.max_cost_usd
                effective_rate = args.rate_limit_rps if args.rate_limit_rps is not None else config.rate_limit_rps
                client = GuardedModelClient(ModelClient(config), max_run_cost_usd=effective_cap, requests_per_second=effective_rate)
            result = run_agent_batch(case_ids, dataset_dir, client, workers=args.workers, case_timeout_seconds=args.case_timeout, checkpoint_path=args.checkpoint, fingerprint=execution_fingerprint(dataset_dir, client))
            if args.report_dir:
                ordered_results = [result["results"].get(case_id, {"case_id": case_id, "status": "not_run"}) for case_id in case_ids]
                usage = client.usage_report() if hasattr(client, "usage_report") else None
                write_development_reports(args.report_dir, ordered_results, usage=usage, run_kind="mock-batch" if args.mock_agent_cases else "live-development-batch")
            if not result["complete"]:
                print(json.dumps({"run_type": "ai_batch", "complete": False, "completed": result["completed_count"], "requested": len(case_ids), "results": result["results"]}, ensure_ascii=False, indent=2, allow_nan=False))
                return 2
            _write_csv(result["plans_in_order"], output_path)
            print(json.dumps({"run_type": "mock_ai_development_batch" if args.mock_agent_cases else "ai_batch", "complete": True, "cases": len(case_ids), "output": str(output_path), "fingerprint": result["fingerprint"], "usage": client.usage_report() if hasattr(client, "usage_report") else {"actual_usage": "mock calls; token counts unavailable"}}, ensure_ascii=False, indent=2, allow_nan=False))
            return 0

        if args.agent_case_id or args.mock_agent_case_id:
            case_id = args.agent_case_id or args.mock_agent_case_id
            bundle = build_case_bundle(case_id, dataset_dir)
            if args.mock_agent_case_id:
                client = OfflineMockAgentClient()
            else:
                config = ModelConfig.from_env()
                config_check = validate_runtime_config(config, max_run_cost_usd=args.max_run_cost_usd)
                if not config_check["valid"]:
                    raise ValueError("AI run unavailable: runtime configuration check failed: " + "; ".join(config_check["errors"]))
                effective_cap = args.max_run_cost_usd if args.max_run_cost_usd is not None else config.max_cost_usd
                effective_rate = args.rate_limit_rps if args.rate_limit_rps is not None else config.rate_limit_rps
                client = GuardedModelClient(ModelClient(config), max_run_cost_usd=effective_cap, requests_per_second=effective_rate)
            result = run_agent_case(bundle, client)
            if args.report_dir:
                write_development_reports(args.report_dir, [result], usage=result.get("usage"), run_kind="mock-agent-case" if args.mock_agent_case_id else "live-agent-case")
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
            if args.mock_agent_case_id:
                print("MOCK AGENT RUN: does not represent a real model analysis.", file=sys.stderr)
            else:
                print("AI agent run; check status and both evaluator verdicts before using the plan.", file=sys.stderr)
            return 0 if result.get("status") == "complete" else 2

        if args.case_id:
            bundle = build_case_bundle(args.case_id, dataset_dir)
            plan = plan_budget(bundle)
            verdict = validate_plan(bundle, plan)
            print(json.dumps({"plan": plan, "numerical_validation": verdict}, ensure_ascii=False, indent=2, allow_nan=False))
            print("Numerical-only development baseline; AI reasoning/creative analysis is not included.", file=sys.stderr)
            return 0 if verdict["verdict"] != "fail" else 2

        if args.check_all:
            case_ids = _read_cases(dataset_dir, samples=False)
            passing = failing = review = 0
            for index, case_id in enumerate(case_ids, 1):
                bundle = build_case_bundle(case_id, dataset_dir)
                verdict = validate_plan(bundle, plan_budget(bundle))["verdict"]
                passing += verdict == "pass"
                failing += verdict == "fail"
                review += verdict == "review"
                if index % 50 == 0 or index == len(case_ids):
                    print(f"Checked {index}/{len(case_ids)} cases", file=sys.stderr)
            print(json.dumps({"run_type": "numerical_development_baseline_smoke_check", "cases": len(case_ids), "pass": passing, "review": review, "fail": failing}, indent=2))
            return 0 if failing == 0 else 2

        if args.samples:
            case_ids = _read_cases(dataset_dir, samples=True)
            references = _sample_reference(dataset_dir)
            verdict_counts = {name: 0 for name in ("pass", "review", "fail")}
            exact_allocations = 0
            metric_matches = metric_comparisons = 0
            for index, case_id in enumerate(case_ids, 1):
                bundle = build_case_bundle(case_id, dataset_dir)
                plan = plan_budget(bundle)
                verdict = validate_plan(bundle, plan)
                verdict_counts[verdict["verdict"]] += 1
                reference = references.get(case_id)
                if reference is not None:
                    exact_allocations += _sample_allocation_signature(plan["allocations_json"]) == _sample_allocation_signature(reference["allocations"])
                    metric_matches += _sample_metric_matches(plan["decision_metrics_json"], reference["metrics"])
                    metric_comparisons += len(reference["metrics"])
                if index % 10 == 0 or index == len(case_ids):
                    print(f"Checked {index}/{len(case_ids)} worked samples", file=sys.stderr)
            print(json.dumps({
                "run_type": "numerical_development_baseline_sample_review",
                "cases": len(case_ids), "validator": verdict_counts,
                "exact_reference_allocation_matches": exact_allocations,
                "reference_metric_rows_matching": metric_matches,
                "reference_metric_rows_compared": metric_comparisons,
            }, indent=2))
            return 0 if verdict_counts["fail"] == 0 else 2

        if not args.write_baseline:
            parser.error("CSV generation requires --write-baseline; this is not the final submission agent.")
        if not args.output:
            parser.error("CSV generation requires --output.")
        output_path = Path(args.output).resolve()
        template_path = (dataset_dir / "output.csv").resolve()
        if output_path == template_path:
            parser.error("Refusing to overwrite the official dataset/output.csv template.")
        if output_path.name.casefold() == "output.csv":
            parser.error("This round must not generate the final root output.csv; use --check-all instead.")

        case_ids = _read_cases(dataset_dir, samples=args.samples)
        checkpoint = Path(args.checkpoint).resolve() if args.checkpoint else None
        completed = _checkpoint_load(checkpoint)
        unexpected = set(completed) - set(case_ids)
        if unexpected:
            raise ValueError(f"Checkpoint contains cases outside this run: {sorted(unexpected)[:5]}")
        for index, case_id in enumerate(case_ids, 1):
            if case_id not in completed:
                bundle = build_case_bundle(case_id, dataset_dir)
                plan = plan_budget(bundle)
                verdict = validate_plan(bundle, plan)
                if verdict["verdict"] == "fail":
                    raise ValueError(f"Numerical validator rejected {case_id}: {verdict['errors']}")
                completed[case_id] = plan
                _checkpoint_write(checkpoint, completed, case_ids)
            if index % 10 == 0 or index == len(case_ids):
                print(f"Planned {index}/{len(case_ids)} cases", file=sys.stderr)
        _write_csv([completed[case_id] for case_id in case_ids], output_path)
        print(f"Wrote numerical-only development baseline to {output_path}", file=sys.stderr)
        return 0
    except (OSError, ValueError, DatasetError, sqlite3.Error) as exc:  # sqlite errors can arise while opening a dataset
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

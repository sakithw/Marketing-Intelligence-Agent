"""Offline-first representative intelligence benchmark; live calls require explicit opt-in."""
from __future__ import annotations

import argparse
import json
import os
import statistics
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from agent.model_client import ModelClient, ModelConfig, ModelResponse, MockModelClient
from agent.orchestrator import enrich_plan
from evaluation.numerical import validate_plan
from evaluation.reasoning import evaluate_reasoning
from optimization.optimizer import plan_budget
from backend.repository import build_case_bundle

DEFAULT_CASES = ("case_01", "case_02", "case_03", "case_04", "case_09", "case_27", "case_32", "case_33", "case_636", "case_637")
EMPTY_ENRICHMENT = {"creative_recommendations_json": [], "comparisons_json": [], "evidence_refs_json": [], "rationale": "Keep the deterministic baseline; no additional claims supplied."}
MOCK_REVIEW = {"verdict": "pass", "severity": "none", "checks": [], "correction_instructions": []}


class ObservedClient:
    """Small measurement wrapper; it preserves the actual client request/response path."""
    def __init__(self, client):
        self.client = client; self.calls = []; self.requests = set(); self.contexts = []

    def record_context(self, compact_bytes, uncompressed_bytes, token_estimate):
        self.contexts.append({"compact_bytes": compact_bytes, "uncompressed_bytes": uncompressed_bytes,
                              "bytes_saved": max(0, uncompressed_bytes - compact_bytes), "estimated_tokens": token_estimate})

    def register_request(self, case_id):
        self.requests.add(str(case_id))
        if hasattr(self.client, "register_request"): self.client.register_request(case_id)

    def complete(self, messages, **kwargs):
        row = {"started": time.perf_counter(), "tool_results_in": sum(m.get("role") == "tool" for m in messages if isinstance(m, dict)), "failed": False}
        try:
            response = self.client.complete(messages, **kwargs)
            row.update({"model": response.model, "retry_count": response.retry_count, "tool_calls": len(response.tool_calls),
                        "input_tokens": response.input_tokens, "output_tokens": response.output_tokens,
                        "estimated_cost_usd": response.estimated_cost_usd})
            if not response.tool_calls and response.content:
                try: response.json_object(); row["structured_json"] = True
                except (ValueError, TypeError): row["structured_json"] = False
            return response
        except Exception as exc:
            row.update({"failed": True, "error_type": type(exc).__name__})
            raise
        finally:
            row["latency_ms"] = round((time.perf_counter() - row["started"]) * 1000)
            row.pop("started", None); self.calls.append(row)

    def complete_json(self, messages, **kwargs):
        response = self.complete(messages, response_format={"type": "json_object"}, **kwargs)
        return response.json_object(), response

    def usage_report(self):
        return self.client.usage_report() if hasattr(self.client, "usage_report") else {"calls": len(self.calls), "records": []}


def run_benchmark(*, case_ids=DEFAULT_CASES, model_names=(), live=False, dataset_dir="dataset", services=None):
    if live:
        if os.environ.get("MARKETING_AGENT_ALLOW_LIVE_BENCHMARK") != "1":
            raise RuntimeError("Live benchmark blocked; explicitly set MARKETING_AGENT_ALLOW_LIVE_BENCHMARK=1 after authorization.")
        config = ModelConfig.from_env()
        if not os.environ.get(config.api_key_env):
            raise RuntimeError("Live benchmark blocked; configured model API credential is absent.")
        if not config.text_model and not config.reasoning_model:
            raise RuntimeError("Live benchmark blocked; set MARKETING_AGENT_TEXT_MODEL or MARKETING_AGENT_REASONING_MODEL.")
    models = tuple(model_names) or ((ModelConfig.from_env().text_model or ModelConfig.from_env().reasoning_model or "configured-model",) if live else ("mock",))
    reports = []
    for model_name in models:
        if live:
            base = ModelConfig.from_env()
            config = replace(base, text_model=model_name if model_name != "mock" else base.text_model)
            client = ModelClient(config)
        else:
            scripted = []
            for _ in case_ids:
                scripted.extend([EMPTY_ENRICHMENT, MOCK_REVIEW])
            client = MockModelClient(scripted)
        observed = ObservedClient(client)
        case_reports = []
        for case_id in case_ids:
            bundle = build_case_bundle(str(case_id), dataset_dir)
            baseline = plan_budget(bundle)
            call_start = len(observed.calls)
            context_start = len(observed.contexts)
            start = time.perf_counter()
            plan = enrich_plan(bundle, baseline, observed, services=services)
            reasoning = evaluate_reasoning(bundle, plan, observed)
            numerical = validate_plan(bundle, plan)
            elapsed_ms = round((time.perf_counter() - start) * 1000)
            model_calls = observed.calls[call_start:]
            context_rows = observed.contexts[context_start:]
            creative_checks = [check for check in reasoning["checks"] if "creative" in check["name"]]
            comparison_checks = [check for check in reasoning["checks"] if "comparison" in check["name"] or "causal" in check["name"]]
            case_reports.append({
                "case_id": str(case_id), "objective": bundle.get("request", {}).get("objective"),
                "structured_output_success": all(call.get("structured_json", True) for call in model_calls if not call.get("tool_calls")),
                "evidence_grounding_pass": all(check["status"] == "pass" for check in reasoning["checks"] if check["name"] in {"evidence_ids_grounded", "creative_citations_resolve", "comparison_evidence_grounded"}),
                "reasoning_verdict": reasoning["verdict"], "reasoning_checks": reasoning["checks"],
                "creative_recommendation_count": len(plan.get("creative_recommendations_json", [])),
                "creative_evaluation_checks": creative_checks,
                "comparison_count": len(plan.get("comparisons_json", [])),
                "comparison_evaluation_checks": comparison_checks,
                "numerical_verdict": numerical.get("verdict"),
                "tool_calls": sum(call.get("tool_calls", 0) for call in model_calls),
                "tool_results": sum(call.get("tool_results_in", 0) for call in model_calls),
                "context_compact_bytes": sum(row["compact_bytes"] for row in context_rows),
                "context_uncompressed_bytes": sum(row["uncompressed_bytes"] for row in context_rows),
                "context_bytes_saved": sum(row["bytes_saved"] for row in context_rows),
                "estimated_context_tokens": sum(row["estimated_tokens"] for row in context_rows),
                "call_failures": sum(bool(call.get("failed")) for call in model_calls),
                "retries": sum(int(call.get("retry_count", 0)) for call in model_calls),
                "latency_ms": elapsed_ms,
            })
        usage = observed.usage_report()
        latencies = [call["latency_ms"] for call in observed.calls]
        reports.append({
            "model": model_name, "mode": "live" if live else "mock", "cases": case_reports,
            "summary": {
                "case_count": len(case_reports),
                "structured_output_success_rate": _rate(row["structured_output_success"] for row in case_reports),
                "evidence_grounding_pass_rate": _rate(row["evidence_grounding_pass"] for row in case_reports),
                "numerical_pass_rate": _rate(row["numerical_verdict"] == "pass" for row in case_reports),
                "reasoning_pass_rate": _rate(row["reasoning_verdict"] == "pass" for row in case_reports),
                "creative_claim_cases": sum(row["creative_recommendation_count"] > 0 for row in case_reports),
                "comparison_claim_cases": sum(row["comparison_count"] > 0 for row in case_reports),
                "tool_calls": sum(row["tool_calls"] for row in case_reports),
                "tool_results": sum(row["tool_results"] for row in case_reports),
                "context_bytes_saved": sum(row["context_bytes_saved"] for row in case_reports),
                "estimated_context_tokens": sum(row["estimated_context_tokens"] for row in case_reports),
                "context_token_savings_are_byte_estimates": True,
                "call_failures": sum(row["call_failures"] for row in case_reports),
                "retries": sum(row["retries"] for row in case_reports),
                "mean_call_latency_ms": statistics.mean(latencies) if latencies else None,
                "p95_call_latency_ms": _percentile(latencies, .95),
                "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                "estimated_cost_usd": usage.get("estimated_cost_usd"), "usage": usage,
                "mock_results_are_not_model_quality_scores": not live,
            },
        })
    return {"benchmark_version": 1, "mode": "live" if live else "mock", "candidate_models": list(models),
            "case_ids": list(case_ids), "reports": reports}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--models", default="", help="Comma-separated text model IDs; live mode requires authorization and configured credentials.")
    parser.add_argument("--case-ids", default=",".join(DEFAULT_CASES))
    parser.add_argument("--dataset-dir", default="dataset")
    parser.add_argument("--output", default=str(Path(tempfile.gettempdir()) / "marketing-agent-benchmark.json"))
    args = parser.parse_args(argv)
    cases = tuple(item.strip() for item in args.case_ids.split(",") if item.strip())
    models = tuple(item.strip() for item in args.models.split(",") if item.strip())
    result = run_benchmark(case_ids=cases, model_names=models, live=args.mode == "live", dataset_dir=args.dataset_dir)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"mode": result["mode"], "case_count": len(cases), "models": list(models or ("mock",)), "output": args.output}, ensure_ascii=False))
    return 0


def _rate(values):
    values = list(values)
    return sum(bool(value) for value in values) / len(values) if values else None


def _percentile(values, fraction):
    if not values: return None
    ordered = sorted(values); return ordered[min(len(ordered) - 1, max(0, int((len(ordered) - 1) * fraction)))]


if __name__ == "__main__":
    raise SystemExit(main())

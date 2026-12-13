"""Integration contracts across retrieval, metrics, agent, and evaluator."""

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
import json
import unittest
from unittest.mock import patch

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))

from agent.model_client import MockModelClient, ModelConfig
from agent.backend_adapter import adapt_backend_bundle, validate_complete_plan
from agent.orchestrator import _tool, enrich_plan, set_allocation_validator
from backend.analysis import calculate_comparison_metrics, estimate_experiment_feasibility
from backend.repository import build_case_bundle
from backend.eligibility import evaluate_creative_eligibility
from backend.runtime import GuardedModelClient
from agent.model_client import ModelAPIError, ModelResponse
from contracts.output import OUTPUT_COLUMNS
from contracts.mcp_overview_export import MCP_OVERVIEW_COLUMNS, adapt_row_for_mcp_overview
from evaluation.numerical import normalize_plan, validate_plan
from evaluation.pipeline import build_backend_services, run_agent_case
from evaluation.reporting import write_development_reports
from evaluation.batch import run_agent_batch, _save_checkpoint, execution_fingerprint
from main import _serialize_plan, validate_runtime_config
from evaluation.reasoning import evaluate_reasoning
from optimization.optimizer import plan_budget
from tests.backend.fixtures import make_bundle


class CrossSubsystemTests(unittest.TestCase):
    def tearDown(self):
        set_allocation_validator(None)

    def test_normalizer_returns_complete_validated_plan(self):
        bundle = make_bundle()
        baseline = plan_budget(bundle)
        proposal = deepcopy(baseline)
        proposal["allocations_json"][0]["allocation_usd"] = 25.129
        result = normalize_plan(bundle, proposal, baseline)
        self.assertTrue(result["accepted"], result["findings"])
        self.assertEqual(tuple(result["normalized_plan"]), OUTPUT_COLUMNS)
        self.assertEqual(result["normalized_plan"]["allocations_json"][0]["allocation_usd"], 25.12)
        self.assertEqual(result["normalized_plan"]["unallocated_budget_usd"], 74.88)

    def test_normalizer_rejects_peer_and_unsupported_allocation(self):
        bundle = make_bundle()
        baseline = plan_budget(bundle)
        proposal = deepcopy(baseline)
        proposal["allocations_json"] = [{"ad_variant_id": "peer_9", "scope": {"scope_id": "scope_1"}, "allocation_usd": 10}]
        result = normalize_plan(bundle, proposal, baseline)
        self.assertFalse(result["accepted"])
        self.assertIn("unsupported_candidate", [x["code"] for x in result["findings"]])

    def test_b_agent_accepts_supported_proposal_through_normalizer(self):
        bundle = make_bundle()
        baseline = plan_budget(bundle)
        response = {"creative_recommendations_json": [], "comparisons_json": [], "evidence_refs_json": [], "rationale": "Evidence-grounded proposal.", "allocation_proposal": [{"ad_variant_id": "ad_01", "scope": {"scope_id": "scope_1"}, "allocation_usd": 25}]}
        set_allocation_validator(lambda b, p: normalize_plan(b, p, baseline))
        plan = enrich_plan(bundle, baseline, MockModelClient([response]))
        self.assertEqual(plan["allocations_json"][0]["allocation_usd"], 25)
        self.assertEqual(plan["unallocated_budget_usd"], 75)
        self.assertTrue(validate_plan(bundle, plan)["valid"])

    def test_comparison_arm_metrics_preserve_cutoff_and_source_ids(self):
        bundle = make_bundle()
        second_delivery = deepcopy(bundle["deliveries"][0])
        second_delivery.update(delivery_id="delivery_2", spend_usd="30")
        bundle["deliveries"].append(second_delivery)
        second_outcome = deepcopy(bundle["outcomes"][0])
        second_outcome.update(delivery_id="delivery_2", report_id="outcome_report_2", count=6)
        bundle["outcomes"].append(second_outcome)
        second_secondary = deepcopy(bundle["secondary_metrics"][0])
        second_secondary.update(delivery_id="delivery_2", report_id="secondary_report_2", numerator=2, denominator=40)
        bundle["secondary_metrics"].append(second_secondary)
        bundle["ab_tests"] = [
            {"comparison_id": "cmp_1", "arm_id": "A", "delivery_id": "delivery_1", "reported_on": "2026-01-05", "assignment_method": "randomized", "changed_element": "opening line", "held_fixed": "same audience, placement, offer"},
            {"comparison_id": "cmp_1", "arm_id": "B", "delivery_id": "delivery_2", "reported_on": "2026-01-05", "assignment_method": "randomized", "changed_element": "opening line", "held_fixed": "same audience, placement, offer"},
            {"comparison_id": "cmp_1", "arm_id": "future", "delivery_id": "delivery_2", "reported_on": "2026-01-11"},
        ]
        result = calculate_comparison_metrics(bundle, "cmp_1")
        self.assertEqual(set(result), {"A", "B"})
        self.assertEqual(result["A"]["primary"]["value"], 5)
        self.assertEqual(result["B"]["primary"]["value"], 5)
        self.assertEqual(result["A"]["secondary"]["value"], 5)
        self.assertIn("outcome_report_2", result["B"]["evidence_source_ids"])

    def test_explicit_experiment_feasibility_and_unknowns(self):
        bundle = make_bundle()
        bundle["request"].update(
            question="Reserve a test budget of $70. Use $25 of media for each arm, 3 days of delivery and 2 days of reporting; starting on 2026-01-11.",
            decision_deadline="2026-01-20",
        )
        result = estimate_experiment_feasibility(bundle, plan_budget(make_bundle()))
        self.assertEqual(result["estimated_cost_usd"], 50)
        self.assertEqual(result["fits_budget"], True)
        self.assertEqual(result["fits_deadline"], True)
        self.assertEqual(result["budget_headroom_after_test_usd"], 20)
        bundle["request"]["question"] = "Consider a test if feasible."
        missing = estimate_experiment_feasibility(bundle)
        self.assertIsNone(missing["estimated_cost_usd"])
        self.assertIsNone(missing["fits_deadline"])

    def test_real_request_experiment_feasibility_keeps_timing_unknown(self):
        dataset = Path(__file__).resolve().parents[3] / "dataset"
        bundle = build_case_bundle("case_636", dataset)
        from backend.analysis import estimate_experiment_feasibility
        result = estimate_experiment_feasibility(bundle, plan_budget(bundle))
        self.assertEqual(result["arm_costs_usd"], [25, 25])
        self.assertEqual(result["budget_headroom_after_test_usd"], 10)
        self.assertIsNone(result["fits_deadline"])

    def test_creative_eligibility_blocks_peer_and_marks_unknown_language(self):
        bundle = make_bundle()
        bundle["ads"][0]["media_paths_resolved"] = ["media/test.jpg"]
        result = evaluate_creative_eligibility(bundle, "ad_01", "scope_1")
        self.assertEqual(result["status"], "review")
        bundle["ads"].append({"ad_id": "peer_1", "campaign_id": "peer", "ad_source": "peer", "evidence_role": "comparison_arm"})
        blocked = evaluate_creative_eligibility(bundle, "peer_1", "scope_1")
        self.assertFalse(blocked["eligible"])

    def test_backend_services_are_wired_to_actual_case_bundle(self):
        dataset = Path(__file__).resolve().parents[3] / "dataset"
        bundle = build_case_bundle("case_01", dataset)
        services = build_backend_services()
        adapted = adapt_backend_bundle(bundle, services)
        self.assertTrue(adapted["candidate_metrics"])
        self.assertEqual(adapted["backend_capabilities"]["candidate_metrics"], "injected_backend_service")
        self.assertIn("comparison_validity_facts", adapted["backend_capabilities"])
        self.assertEqual(adapted["video_windows"], bundle["video_windows"])
        comparison_id = bundle["ab_tests"][0]["comparison_id"]
        self.assertIn(str(comparison_id), adapted["comparison_validity"])
        plan = plan_budget(bundle)
        checked = validate_complete_plan(bundle, plan, services)
        self.assertEqual(tuple(checked["normalized_plan"]), OUTPUT_COLUMNS)
        ad = next(x for x in bundle["ads"] if x.get("ad_source") == "campaign")
        scope = next(x for x in bundle["scopes"] if x.get("evidence_role") == "case_scope")
        eligibility = _tool(adapted, "check_creative_eligibility", {"ad_id": ad["ad_id"], "scope_id": scope["scope_id"]}, services=services)
        self.assertNotEqual(eligibility["status"], "unavailable")
        feasibility = _tool(adapted, "check_experiment_feasibility", {"proposal": {}}, services=services)
        self.assertEqual(feasibility["status"], "evaluated")
        self.assertIn("available_for_test_usd", feasibility["backend_result"])

    def test_combined_mechanical_and_reasoning_evaluators(self):
        bundle = make_bundle()
        plan = plan_budget(bundle)
        self.assertEqual(validate_plan(bundle, plan)["verdict"], "pass")
        self.assertEqual(evaluate_reasoning(bundle, plan, None)["verdict"], "pass")

    def test_end_to_end_mock_agent_requires_both_model_stages(self):
        bundle = make_bundle()
        mock = MockModelClient([
            {"creative_recommendations_json": [], "comparisons_json": [], "evidence_refs_json": [], "rationale": "Mock evidence-grounded rationale."},
            {"verdict": "pass", "checks": []},
        ])
        result = run_agent_case(bundle, mock)
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["model_calls"], 2)
        self.assertEqual(tuple(result["plan"]), OUTPUT_COLUMNS)
        combined = next(row for row in result["evaluation"]["checks"] if row["name"] == "comparison_and_causal_validity")
        self.assertEqual(combined["status"], "pass", combined)

    def test_end_to_end_mock_malformed_response_is_never_success(self):
        bundle = make_bundle()
        result = run_agent_case(bundle, MockModelClient(["not-json"]))
        self.assertNotEqual(result["status"], "complete")
        self.assertIsNone(result["plan"])

    def test_batch_checkpoint_resumes_only_matching_fingerprint(self):
        dataset = Path(__file__).resolve().parents[3] / "dataset"
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / "checkpoint.json"
            responses = [response for _ in range(2) for response in (
                {"creative_recommendations_json": [], "comparisons_json": [], "evidence_refs_json": [], "rationale": "Mock batch."},
                {"verdict": "pass", "checks": []},
            )]
            client = MockModelClient(responses)
            first = run_agent_batch(["case_01"], dataset, client, workers=1, checkpoint_path=checkpoint, fingerprint="fixed-test-fingerprint")
            self.assertTrue(first["complete"])
            self.assertEqual(len(first["plans_in_order"]), 1)
            second = run_agent_batch(["case_01"], dataset, client, workers=1, checkpoint_path=checkpoint, fingerprint="fixed-test-fingerprint")
            self.assertTrue(second["complete"])
            self.assertEqual(len(client.calls), 2)
            with self.assertRaises(ValueError):
                run_agent_batch(["case_01"], dataset, client, checkpoint_path=checkpoint, fingerprint="stale-fingerprint")

    def test_queued_batch_case_timeout_starts_when_worker_begins(self):
        def slow_case(case_id, dataset_dir, model_client):
            time.sleep(0.12)
            return {"case_id": case_id, "status": "complete", "plan": {"case_id": case_id}}

        with patch("evaluation.batch._run_one", side_effect=slow_case):
            result = run_agent_batch(["first", "second"], ".", None, workers=1,
                                     case_timeout_seconds=0.18, fingerprint="timeout-test")
        self.assertTrue(result["complete"], result["results"])
        self.assertEqual(result["completed_count"], 2)

    def test_concurrent_checkpoint_replacements_remain_parseable(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / "batch.json"
            def write(i):
                _save_checkpoint(checkpoint, "same-fingerprint", {f"case_{i}": {"status": "complete", "plan": {"case_id": f"case_{i}"}}})
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(write, range(12)))
            payload = json.loads(checkpoint.read_text(encoding="utf-8"))
            self.assertEqual(payload["fingerprint"], "same-fingerprint")
            self.assertIn(payload["results"][next(iter(payload["results"]))]["status"], {"complete"})

    def test_fingerprint_changes_when_data_or_prompts_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dataset, code = root / "dataset", root / "code"
            dataset.mkdir(); code.mkdir()
            data_file, prompt_file = dataset / "requests.csv", code / "prompt.md"
            data_file.write_text("case_id\nA\n", encoding="utf-8")
            prompt_file.write_text("v1", encoding="utf-8")
            original = execution_fingerprint(dataset, code_dir=code)
            prompt_file.write_text("v2", encoding="utf-8")
            self.assertNotEqual(original, execution_fingerprint(dataset, code_dir=code))

    def test_csv_row_serialization_preserves_exact_contract(self):
        row = _serialize_plan(plan_budget(make_bundle()))
        self.assertEqual(tuple(row), OUTPUT_COLUMNS)
        import json
        self.assertIsInstance(json.loads(row["allocations_json"]), list)

    def test_conflicting_overview_export_adapter_is_isolated_and_value_preserving(self):
        row = _serialize_plan(plan_budget(make_bundle()))
        adapted = adapt_row_for_mcp_overview(row)
        self.assertEqual(tuple(adapted), MCP_OVERVIEW_COLUMNS)
        self.assertEqual(adapted["allocation_plan_json"], row["allocations_json"])
        self.assertEqual(adapted["metrics_json"], row["decision_metrics_json"])
        with self.assertRaises(ValueError):
            adapt_row_for_mcp_overview({"case_id": row["case_id"]})

    def test_cost_cap_requires_prices_and_stops_before_network(self):
        class Config:
            max_tokens = 100
            prices_per_million = {}
            def model_for(self, task): return "m"
        class Client:
            config = Config()
            usage = []
            def complete(self, *args, **kwargs): raise AssertionError("provider call must be blocked")
        guarded = GuardedModelClient(Client(), max_run_cost_usd="1.00")
        with self.assertRaises(ModelAPIError):
            guarded.complete([{"role": "user", "content": "x"}], task="text")

    def test_cost_cap_uses_configured_model_prices(self):
        from decimal import Decimal
        class Config:
            max_tokens = 100
            prices_per_million = {"m": (Decimal("1"), Decimal("1"))}
            def model_for(self, task): return "m"
        class Client:
            config = Config()
            usage = []
            def complete(self, *args, **kwargs): return ModelResponse("{}", model="m", estimated_cost_usd="0.00001")
        guarded = GuardedModelClient(Client(), max_run_cost_usd="1.00")
        guarded.complete([{"role": "user", "content": "x"}], task="text")
        self.assertEqual(guarded.usage_report()["run_cost_guard"]["estimated_spend_usd"], "0.00001")

    def test_runtime_configuration_validation_checks_caps_without_leaking_key(self):
        env = {
            "MARKETING_AGENT_FREE_ONLY": "true",
            "MARKETING_AGENT_FREE_TIER_CONFIRMED": "true",
            "MARKETING_AGENT_GEMINI_PROJECT_ID": "default-gemini-project",
            "MARKETING_AGENT_GEMINI_KEY_PROJECT_CONFIRMED": "true",
            "MARKETING_AGENT_API_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "MARKETING_AGENT_API_KEY_ENV": "GEMINI_API_KEY",
            "GEMINI_API_KEY": "test-secret-must-not-appear",
            "MARKETING_AGENT_TEXT_MODEL": "gemini-3.8-flash",
            "MARKETING_AGENT_VISION_MODEL": "gemini-3.8-flash",
            "MARKETING_AGENT_REASONING_MODEL": "gemini-3.8-flash",
            "MARKETING_AGENT_MODEL_CAPABILITIES": json.dumps({"gemini-3.8-flash": {"tools": True, "json_mode": True, "vision": True}}),
            "MARKETING_AGENT_MODEL_PRICES": json.dumps({"gemini-3.8-flash": [0, 0]}),
            "MARKETING_AGENT_MODEL_PRICES_SOURCE": "https://ai.google.dev/gemini-api/docs/pricing",
            "MARKETING_AGENT_MODEL_PRICES_AS_OF": "2026-12-13",
            "MARKETING_AGENT_MAX_COST_USD": "0.00",
            "MARKETING_AGENT_MAX_DAILY_REQUESTS": "10",
            "MARKETING_AGENT_MAX_INPUT_TOKENS_PER_MINUTE": "5000",
            "MARKETING_AGENT_MAX_CONCURRENCY": "2",
            "MARKETING_AGENT_RATE_LIMIT_RPS": "1.5",
            "MARKETING_AGENT_REPAIR_LIMIT": "0",
        }
        config = ModelConfig.from_env(env)
        checked = validate_runtime_config(config, env=env)
        self.assertTrue(checked["valid"], checked["errors"])
        self.assertEqual(checked["repair_limit"], 0)
        self.assertEqual(checked["rate_limit_rps"], 1.5)
        self.assertEqual(checked["network_calls_made"], 0)
        self.assertNotIn("test-secret-must-not-appear", json.dumps(checked))
        uncapped_env = {k: v for k, v in env.items() if k != "MARKETING_AGENT_MAX_COST_USD"}
        missing_cap = validate_runtime_config(ModelConfig.from_env(uncapped_env), env=uncapped_env)
        self.assertFalse(missing_cap["valid"])
        self.assertTrue(any("maximum run cost" in x for x in missing_cap["errors"]))

    def test_mock_development_reports_do_not_invent_usage(self):
        result = {"case_id": "case_mock", "status": "complete", "model_calls": 2, "evaluation": {"verdict": "needs_review", "model_review_available": False, "checks": []}}
        with tempfile.TemporaryDirectory() as temporary:
            evaluation, usage = write_development_reports(temporary, [result], run_kind="mock-agent-case")
            eval_text, usage_text = evaluation.read_text(encoding="utf-8"), usage.read_text(encoding="utf-8")
        self.assertIn("case_mock", eval_text)
        self.assertIn("Mock calls: 2", usage_text)
        self.assertIn("unknown (mock calls do not provide token usage)", usage_text)


if __name__ == "__main__":
    unittest.main()

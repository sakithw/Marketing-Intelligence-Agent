from __future__ import annotations

import csv
import os
import tempfile
import threading
import time
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from agent.backend_adapter import BackendServices, adapt_backend_bundle, validate_complete_plan
from agent.model_client import ModelAPIError, ModelClient, ModelConfig
from agent.orchestrator import _context_outline, _tool, enrich_plan
from comparisons.analysis import analyze_comparison, classify_design, classify_test_feasibility
from creative.cache import AnalysisCache
from creative.media import MediaUnavailable, encode_image, extract_video_frames, probe_video, select_video_timestamps
from evaluation.reasoning import evaluate_reasoning, evaluate_with_repair


ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "dataset"
PINNED_BACKEND = Path(os.environ.get("MARKETING_AGENT_TEST_BACKEND_ROOT", ROOT)).resolve()


def _bundle():
    return {
        "case_id": "case_test", "request": {"case_id": "case_test", "as_of": "2026-10-01", "objective": "cost_per_outcome",
            "success_event": "order", "secondary_metric": "return_rate", "secondary_operator": "<=", "secondary_limit_pct": 8},
        "as_of": "2026-10-01", "scopes": [{"scope_id": "scope_1", "eligible": 1, "language": "en-US"}],
        "ads": [{"ad_id": "ad_1", "ad_copy": "Buy now", "cta": "Shop now", "media_path": "media/x.jpg"}],
        "deliveries": [{"delivery_id": "delivery_1", "ad_id": "ad_1", "scope_id": "scope_1", "delivery_date": "2026-09-01"}],
        "outcomes": [{"report_id": "out_1", "delivery_id": "delivery_1", "event": "order", "stage": "outcome", "reported_on": "2026-09-10", "window_days": 7}],
        "secondary_metrics": [{"report_id": "sec_1", "delivery_id": "delivery_1", "metric": "return_rate", "reported_on": "2026-09-10", "window_days": 7}],
        "ab_tests": [{"comparison_id": "cmp_1", "arm_id": "A", "delivery_id": "delivery_1", "reported_on": "2026-09-10",
            "assignment_method": "Randomized mutually exclusive subjects", "changed_element": "Opening line", "held_fixed": "Same audience, placement, offer and CTA"}],
        "video_segments": [], "evidence_refs": [{"source_id": "out_1", "detail": "outcome report"}, {"source_id": "sec_1", "detail": "guardrail report"}],
        "candidate_metrics": [{"ad_variant_id": "ad_1", "scope": {"scope_id": "scope_1"}, "primary": {"name": "cost_per_outcome", "value": 2, "status": "confirmed"},
            "secondary": {"name": "return_rate", "value": 4, "status": "confirmed", "operator": "<=", "limit": 8}, "evidence_source_ids": ["out_1", "sec_1"]}],
    }


def _plan():
    return {"case_id": "case_test", "allocations_json": [{"ad_variant_id": "ad_1", "scope": {"scope_id": "scope_1"}, "allocation_usd": 10}],
        "unallocated_budget_usd": 0, "decision_metrics_json": [{"ad_variant_id": "ad_1", "scope": {"scope_id": "scope_1"},
            "primary": {"name": "cost_per_outcome", "value": 2, "unit": "USD", "status": "confirmed"},
            "secondary": {"name": "return_rate", "value": 4, "unit": "percent", "status": "confirmed", "operator": "<=", "limit": 8}}],
        "creative_recommendations_json": [], "comparisons_json": [], "evidence_refs_json": [{"source_id": "out_1", "detail": "outcome report"}],
        "rationale": "Allocated the supported placement using confirmed qualifying outcomes and the return guardrail."}


class BackendAdapterTests(unittest.TestCase):
    def test_candidate_metrics_and_comparison_services_are_adapted_without_calculation(self):
        source = _bundle()
        services = BackendServices(
            candidate_metrics=lambda bundle: bundle["candidate_metrics"],
            comparison_metrics=lambda bundle, comparison_id: {"arm_1": {"primary": {"status": "confirmed"}, "secondary": {"status": "confirmed"}}},
            comparison_validity=lambda bundle, comparison_id: {"audit_flags": []},
            video_windows=lambda bundle: {"delivery_1": {"start_ms": 1000, "end_ms": 5000}},
            creative_eligibility=lambda bundle, ad_id, scope_id: {"eligible": True},
        )
        adapted = adapt_backend_bundle(source, services)
        self.assertEqual(adapted["candidate_evidence_by_pair"][("ad_1", "scope_1")], ["out_1", "sec_1"])
        self.assertEqual(adapted["comparison_results"]["cmp_1"]["arm_1"]["primary"]["status"], "confirmed")
        self.assertEqual(adapted["comparison_validity"]["cmp_1"], {"audit_flags": []})
        self.assertEqual(adapted["video_windows"][0], {"delivery_id": "delivery_1", "start_ms": 1000, "end_ms": 5000})
        self.assertEqual(adapted["backend_capabilities"]["creative_eligibility"], "injected")
        self.assertEqual(source.get("video_windows"), None)

    def test_incomplete_or_boolean_validator_is_rejected(self):
        bundle = _bundle(); candidate = _plan()
        self.assertIsNone(validate_complete_plan(bundle, candidate, BackendServices(plan_validator=lambda *_: True)))
        accepted = validate_complete_plan(bundle, candidate, BackendServices(plan_validator=lambda *_: {"verdict": "pass", "checks": []}))
        self.assertEqual(accepted["normalized_plan"], candidate)

    def test_experiment_service_unavailable_does_not_invent_quote(self):
        result = _tool(adapt_backend_bundle(_bundle()), "check_experiment_feasibility", {"proposal": {"control": "A", "treatment": "B"}})
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["fits_budget"])

    def test_creative_eligibility_tool_uses_injected_backend(self):
        from agent.orchestrator import _tools
        bundle = _bundle()
        services = BackendServices(creative_eligibility=lambda current, ad_id, scope_id: {
            "ad_id": ad_id, "scope_id": scope_id, "status": "review", "eligible": None, "checks": []
        })
        response = _tool(bundle, "check_creative_eligibility", {"ad_id": "ad_1", "scope_id": "scope_1"}, services=services)
        self.assertEqual(response["status"], "review")
        self.assertIn("check_creative_eligibility", {tool["function"]["name"] for tool in _tools()})
        unavailable = _tool(bundle, "check_creative_eligibility", {"ad_id": "ad_1", "scope_id": "scope_1"},
                            services=BackendServices(creative_eligibility=lambda *_: (_ for _ in ()).throw(RuntimeError())))
        self.assertEqual(unavailable["status"], "unavailable")

    def test_runtime_rate_and_repair_fields_match_r04_wrapper_contract(self):
        config = ModelConfig.from_env({"MARKETING_AGENT_RATE_LIMIT_RPS": "2.5", "MARKETING_AGENT_REPAIR_LIMIT": "0"})
        self.assertEqual(config.rate_limit_rps, 2.5)
        self.assertEqual(config.repair_limit, 0)

    def test_precomputed_backend_feasibility_is_promoted_and_not_reestimated(self):
        bundle = _bundle()
        bundle["data_quality"] = {"experiment_feasibility": {"status": "evaluated", "fits_budget": False,
            "fits_deadline": None, "one_time_fee_usd": 125, "arm_costs_usd": [100, 100]}}
        adapted = adapt_backend_bundle(bundle)
        self.assertEqual(adapted["backend_capabilities"]["experiment_feasibility"], "precomputed_backend_bundle")
        result = _tool(adapted, "check_experiment_feasibility", {"proposal": {"control": "A", "treatment": "B"}})
        self.assertEqual(result["status"], "evaluated")
        self.assertEqual(result["backend_result"]["one_time_fee_usd"], 125)
        self.assertIsNone(result["backend_result"]["fits_deadline"])

    def test_prompt_context_deduplicates_metrics_without_losing_selected_rows(self):
        adapted = adapt_backend_bundle(_bundle())
        outline = _context_outline(adapted, _plan(), ["request", "candidate_metrics"])
        self.assertLess(outline["_context_bytes"], outline["_uncompressed_context_bytes"])
        self.assertNotIn("source_id_index", outline)
        self.assertEqual(len(outline["base_plan"]["decision_metrics_json"]), 1)


class MediaFallbackTests(unittest.TestCase):
    def test_jpeg_decode_resize_and_encoding(self):
        image = next((DATASET / "media").rglob("*.jpg"))
        result = encode_image(image, max_side=64, quality=80)
        self.assertGreater(result["width"], 0); self.assertGreater(result["height"], 0)
        self.assertLessEqual(max(result["encoded_width"], result["encoded_height"]), 64)
        self.assertTrue(result["resized"]); self.assertTrue(result["data_url"].startswith("data:image/jpeg;base64,"))

    def test_all_mp4_metadata_is_parsed_without_ffprobe(self):
        videos = list((DATASET / "media").rglob("*.mp4"))
        self.assertEqual(len(videos), 28)
        results = [probe_video(path, ffprobe="definitely-missing-ffprobe") for path in videos]
        self.assertTrue(all(row["metadata_source"] == "iso_bmff" and row["decoded_frames"] is False for row in results))
        self.assertTrue(all(row["duration_seconds"] > 0 and row["width"] > 0 and row["height"] > 0 for row in results))

    def test_invalid_video_window_and_segment_detection(self):
        self.assertEqual(select_video_timestamps(10, window=(8, 4)), [])
        self.assertEqual(select_video_timestamps(10, window=(12, 15)), [])
        times = select_video_timestamps(10, [{"segment_start_ms": 1000, "segment_end_ms": 900, "cta_clicks": 99}], window=(0, 5))
        self.assertNotIn(0.95, times)
        video = next((DATASET / "media").rglob("*.mp4"))
        with self.assertRaises(MediaUnavailable): extract_video_frames(video, [0], ffmpeg="definitely-missing-ffmpeg")

    def test_cache_singleflight_computes_once(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = AnalysisCache(temp); count = []; barrier = threading.Barrier(5)
            def compute():
                count.append(1); time.sleep(.02); return {"value": 7}
            def worker():
                barrier.wait(); return cache.get_or_compute("same-key", compute)
            with ThreadPoolExecutor(max_workers=5) as pool: results = list(pool.map(lambda _: worker(), range(5)))
            self.assertEqual(len(count), 1)
            self.assertEqual([item[0]["value"] for item in results], [7] * 5)
            self.assertEqual(sum(not hit for _, hit in results), 1)


class ComparisonAndEvaluatorMutationTests(unittest.TestCase):
    def test_negated_contamination_note_is_not_marked_invalid(self):
        self.assertEqual(classify_design([{"arm_id": "A", "delivery_id": "d1", "assignment_method": "Randomized; no household overlap or repeat shoppers", "changed_element": "Opening line", "held_fixed": "Same audience, placement and offer"}])["design_class"], "isolated_creative_effect")

    def test_reporting_window_mismatch_makes_comparison_inconclusive(self):
        bundle = _bundle(); bundle["deliveries"].append({"delivery_id": "delivery_2", "ad_id": "ad_2", "scope_id": "scope_1", "delivery_date": "2026-09-01"})
        bundle["ads"].append({"ad_id": "ad_2", "ad_copy": "Buy now", "cta": "Shop now"})
        bundle["ab_tests"].append({"comparison_id": "cmp_1", "arm_id": "B", "delivery_id": "delivery_2", "reported_on": "2026-09-10", "assignment_method": "Randomized mutually exclusive subjects", "changed_element": "Opening line", "held_fixed": "Same audience, placement, offer and CTA"})
        bundle["outcomes"].append({"report_id": "out_2", "delivery_id": "delivery_2", "event": "order", "stage": "outcome", "reported_on": "2026-09-10", "window_days": 30})
        bundle["secondary_metrics"].append({"report_id": "sec_2", "delivery_id": "delivery_2", "metric": "return_rate", "reported_on": "2026-09-10", "window_days": 7})
        bundle["comparison_results"] = {"cmp_1": {"A": {"primary": {"status": "confirmed"}, "secondary": {"status": "confirmed"}}, "B": {"primary": {"status": "confirmed"}, "secondary": {"status": "confirmed"}}}}
        result = analyze_comparison(bundle, "cmp_1")
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(result["reporting_window_check"]["status"], "mismatch")

    def test_false_creative_claim_and_nonisolated_causal_claim_fail(self):
        bundle = _bundle(); plan = _plan()
        plan["creative_recommendations_json"] = [{"ad_variant_id": "ad_1", "element": "product image", "proposed_change": "Make the product larger", "claim_type": "creative_observation", "evidence_refs": ["out_1"]}]
        plan["evidence_refs_json"].append({"source_id": "sec_1", "detail": "guardrail"})
        review = evaluate_reasoning(bundle, plan)
        self.assertEqual(review["verdict"], "needs_review")
        self.assertIn("creative_observation_has_inspection_record", {x["name"] for x in review["checks"] if x["status"] == "fail"})
        plan["creative_recommendations_json"] = []
        plan["comparisons_json"] = [{"comparison_id": "cmp_1", "status": "analyzed", "arms": ["A", "B"], "varied": ["opening line"], "held_fixed": ["audience"], "finding": "The line caused lift", "evidence_refs": ["out_1"]}]
        review = evaluate_reasoning(bundle, plan)
        self.assertEqual(review["verdict"], "needs_review")

    def test_independent_evaluator_rejects_targeted_semantic_mutations(self):
        bundle = _bundle()
        plan = _plan()
        plan["creative_recommendations_json"] = [{"ad_variant_id": "ad_1", "element": "visual at 08 seconds", "proposed_change": "Use this scene", "language": "es", "claim_type": "creative_observation", "evidence_refs": ["out_1"], "inspection_evidence": {"ad_id": "ad_1", "media_path": "media/x.jpg", "observation": {"timestamped_observations": []}, "extracted_frames": [{"frame_pts_seconds": 2.0}]}}]
        plan["comparisons_json"] = [{"comparison_id": "cmp_1", "status": "analyzed", "arms": [], "varied": ["opening"], "held_fixed": [], "success_event": "signup", "finding": "This caused cost per outcome to fall." , "evidence_refs": ["out_1"]}]
        plan["evidence_refs_json"] = [{"source_id": "out_1", "detail": "outcome report"}, {"source_id": "fake_report", "detail": "invented"}]
        bundle["outcomes"][0]["reported_on"] = "2026-10-10"
        bundle["ads"][0]["ad_source"] = "peer"
        bundle["ab_tests"][0]["assignment_method"] = "Observational; separate audiences and placement"
        plan["creative_recommendations_json"].append({"ad_variant_id": "ad_1", "element": "performance", "proposed_change": "Use peer performance as a benchmark", "claim_type": "performance_association", "evidence_refs": ["out_1"]})
        plan["rationale"] = "Do not recommend ad_1, but allocate it."
        plan["decision_metrics_json"][0]["primary"]["status"] = "pending"
        bundle["experiment_feasibility"] = {"estimated_cost_usd": 250, "available_for_test_usd": 100, "one_time_fee_usd": 75, "fits_budget": False, "delivery_and_reporting_days": 28, "final_evidence_date": "2026-11-01", "decision_deadline": "2026-10-15", "fits_deadline": False}
        bundle["backend_capabilities"] = {"experiment_feasibility": "precomputed_backend_bundle"}
        plan["comparisons_json"].append({"comparison_id": None, "status": "proposed", "arms": ["control", "treatment"], "varied": ["headline"], "held_fixed": ["audience"], "control": "A", "treatment": "B", "primary_metric": "orders", "secondary_guardrail": "return_rate", "minimum_criteria": "Improve orders", "switch_rule": "Switch after review", "feasibility": "available"})

        verdict = evaluate_reasoning(bundle, plan)
        failures = {check["name"] for check in verdict["checks"] if check["status"] == "fail"}
        expected = {
            "evidence_ids_grounded", "creative_observation_matches_inspected_content", "creative_language_compatibility",
            "creative_timestamps_grounded", "peer_performance_requires_comparable_evidence", "cutoff_respected",
            "comparison_validity_matches_backend", "causal_claim_requires_isolated_test", "rationale_matches_allocation",
            "allocation_uncertainty_is_disclosed", "experiment_feasibility_not_invented",
        }
        self.assertTrue(expected.issubset(failures), expected - failures)

    def test_repair_cannot_change_allocations_without_backend_validator(self):
        bundle = _bundle(); plan = _plan(); invalid = {**plan, "evidence_refs_json": [{"source_id": "unknown", "detail": "bad"}]}
        proposal = {**plan, "allocations_json": [{"ad_variant_id": "ad_1", "scope": {"scope_id": "scope_1"}, "allocation_usd": 99}]}
        result, verdict = evaluate_with_repair(bundle, invalid, None, lambda *_: proposal)
        self.assertEqual(result["allocations_json"], invalid["allocations_json"])
        self.assertEqual(verdict["verdict"], "needs_review")

    def test_runtime_repair_limit_zero_skips_second_model_call(self):
        from agent.model_client import MockModelClient
        bundle, plan = _bundle(), _plan()
        model = MockModelClient([{"evidence_refs_json": [{"source_id": "invented"}], "rationale": "unsupported"}])
        model.config = ModelConfig(repair_limit=0)
        result = enrich_plan(bundle, plan, model)
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(result["evidence_refs_json"], plan["evidence_refs_json"])

    def test_mock_independent_review_must_return_verdict(self):
        class BadReview:
            def complete_json(self, *args, **kwargs): return ({"checks": []}, None)
        verdict = evaluate_reasoning(_bundle(), _plan(), BadReview())
        self.assertEqual(verdict["verdict"], "needs_review")


class ModelBudgetAndConcurrencyTests(unittest.TestCase):
    def test_cost_limit_blocks_before_network(self):
        opener = lambda *args, **kwargs: self.fail("budget guard should block before network")
        config = ModelConfig(api_key_env="ROUND3_KEY", text_model="m", max_tokens=1800,
                             prices_per_million={"m": (Decimal("1"), Decimal("2"))}, max_cost_usd=Decimal("0.0001"))
        client = ModelClient(config, opener=opener)
        with patch.dict(os.environ, {"ROUND3_KEY": "not-a-real-key"}):
            with self.assertRaisesRegex(ModelAPIError, "cost limit"): client.complete([{"role": "user", "content": "x"}])

    def test_failed_retries_are_in_usage_report(self):
        def opener(*args, **kwargs): raise urllib.error.URLError("offline")
        client = ModelClient(ModelConfig(api_key_env="ROUND3_KEY", text_model="m", retry_limit=1), opener=opener, sleeper=lambda _: None)
        with patch.dict(os.environ, {"ROUND3_KEY": "not-a-real-key"}):
            with self.assertRaises(ModelAPIError): client.complete([], case_id="case_test")
        report = client.usage_report()
        self.assertEqual((report["calls"], report["failed_calls"], report["retry_attempts"], report["attempts"]), (1, 1, 1, 2))

    def test_concurrency_limit_and_usage_are_thread_safe(self):
        active = 0; maximum = 0; lock = threading.Lock()
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'{"model":"m","choices":[{"message":{"content":"{}"}}],"usage":{"prompt_tokens":1,"completion_tokens":1}}'
        def opener(*args, **kwargs):
            nonlocal active, maximum
            with lock: active += 1; maximum = max(maximum, active)
            time.sleep(.02)
            with lock: active -= 1
            return Response()
        client = ModelClient(ModelConfig(api_key_env="ROUND3_KEY", text_model="m", max_concurrency=2), opener=opener)
        with patch.dict(os.environ, {"ROUND3_KEY": "not-a-real-key"}):
            with ThreadPoolExecutor(max_workers=5) as pool: list(pool.map(lambda _: client.complete([], case_id="same"), range(5)))
        self.assertLessEqual(maximum, 2)
        self.assertEqual(client.usage_report()["calls"], 5)


@unittest.skipUnless((PINNED_BACKEND / "code" / "backend" / "repository.py").is_file(), "pinned backend is loaded only when MARKETING_AGENT_TEST_BACKEND_ROOT is set")
class PinnedWorkedSampleIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from backend.repository import build_case_bundle
        from optimization.optimizer import plan_budget
        cls.build_case_bundle = staticmethod(build_case_bundle)
        cls.plan_budget = staticmethod(plan_budget)

    def test_all_37_worked_samples_match_actual_bundle_and_plan_shapes(self):
        from contracts.output import OUTPUT_COLUMNS
        from optimization.optimizer import rank_feasible_candidates
        sample_file = DATASET / "sample_marketing_requests.csv"
        if not sample_file.is_file(): self.skipTest("worked sample CSV unavailable")
        with sample_file.open(encoding="utf-8-sig", newline="") as handle: requests = list(csv.DictReader(handle))
        self.assertEqual(len(requests), 37)
        for request in requests:
            bundle = self.build_case_bundle(request["case_id"], DATASET)
            plan = self.plan_budget(bundle)
            self.assertEqual(tuple(plan.keys()), OUTPUT_COLUMNS)
            adapted = adapt_backend_bundle(bundle)
            self.assertTrue(adapted["candidate_metrics"])
            self.assertTrue(adapted["evidence_by_id"])
            for row in adapted["candidate_metrics"]:
                pair = (str(row["ad_variant_id"]), str(row["scope"]["scope_id"]))
                ids = adapted["candidate_evidence_by_pair"].get(pair, [])
                self.assertTrue(set(ids).issubset(adapted["evidence_by_id"]))
            for candidate in rank_feasible_candidates(bundle):
                self.assertIn(candidate["ad_variant_id"], {a["ad_id"] for a in bundle["ads"] if a.get("ad_source") == "campaign"})
            if bundle["ab_tests"]:
                analysis = analyze_comparison(adapted, bundle["ab_tests"][0]["comparison_id"])
                comparison_id = str(bundle["ab_tests"][0]["comparison_id"])
                expected_arms = bundle.get("comparison_results", {}).get(comparison_id, {})
                for arm in analysis.get("arms", []):
                    if arm["arm_id"] in expected_arms:
                        self.assertEqual(arm.get("metrics"), expected_arms[arm["arm_id"]])
                self.assertIn(analysis["status"], {"inconclusive", "analyzed"})
            review = evaluate_reasoning(bundle, plan)
            self.assertEqual(review["verdict"], "pass", (request["case_id"], [x for x in review["checks"] if x["status"] == "fail"]))

    def test_pinned_numeric_validator_adapter_returns_complete_normalized_baseline(self):
        from backend.repository import build_case_bundle
        from optimization.optimizer import plan_budget
        bundle = build_case_bundle("case_01", DATASET); plan = plan_budget(bundle)
        result = validate_complete_plan(bundle, plan)
        self.assertIsNotNone(result)
        self.assertEqual(tuple(result["normalized_plan"].keys()), tuple(plan.keys()))
        self.assertEqual(result["backend_result"]["verdict"], "pass")

    def test_actual_backend_services_and_normalizer_adapter(self):
        from backend.repository import build_case_bundle
        from backend.metrics import candidate_metrics
        from backend.analysis import calculate_comparison_metrics, estimate_experiment_feasibility
        from optimization.optimizer import plan_budget
        from evaluation.numerical import normalize_plan
        bundle = build_case_bundle("case_01", DATASET); baseline = plan_budget(bundle)
        services = BackendServices(
            candidate_metrics=candidate_metrics,
            comparison_metrics=calculate_comparison_metrics,
            video_windows=lambda value: value.get("video_windows", []),
            experiment_feasibility=lambda value, proposal: estimate_experiment_feasibility(value, proposal.get("rollout_plan", baseline)),
            plan_validator=lambda value, candidate: normalize_plan(value, dict(candidate), baseline),
        )
        service_bundle = dict(bundle); service_bundle.pop("comparison_results", None); service_bundle.pop("video_windows", None)
        adapted = adapt_backend_bundle(service_bundle, services)
        self.assertTrue(adapted["candidate_metrics"])
        self.assertEqual(adapted["backend_capabilities"]["comparison_metrics"], "injected_backend_service")
        self.assertEqual(adapted["backend_capabilities"]["video_windows"], "injected_backend_service")
        self.assertEqual(adapted["backend_capabilities"]["comparison_validity_facts"], "raw_assignments_only")
        if bundle["ab_tests"]:
            comparison_id = bundle["ab_tests"][0]["comparison_id"]
            self.assertTrue(adapted["comparison_results"].get(str(comparison_id)))
        feasible = _tool(adapted, "check_experiment_feasibility", {"proposal": {"control": "existing", "treatment": "one change"}}, services=services)
        self.assertIn(feasible["status"], {"evaluated", "insufficient_explicit_inputs"})
        self.assertIn("backend_result", feasible)
        accepted = validate_complete_plan(bundle, baseline, services)
        self.assertIsNotNone(accepted)
        invalid = dict(baseline); invalid["allocations_json"] = [{"ad_variant_id": "invented", "scope": {"scope_id": "invented"}, "allocation_usd": 1}]
        self.assertIsNone(validate_complete_plan(bundle, invalid, services))

    def test_completed_a_r04_service_builder_and_reporting_contract(self):
        from backend.repository import build_case_bundle
        from optimization.optimizer import plan_budget
        from evaluation.pipeline import build_backend_services
        from evaluation.reporting import evaluate_case
        services = build_backend_services()
        for name in ("candidate_metrics", "comparison_metrics", "comparison_validity", "video_windows",
                     "creative_eligibility", "experiment_feasibility", "plan_validator"):
            self.assertTrue(callable(getattr(services, name)), name)
        bundle = build_case_bundle("case_01", DATASET)
        adapted = adapt_backend_bundle(bundle, services)
        self.assertEqual(adapted["backend_capabilities"]["comparison_validity_facts"], "injected_backend_service")
        self.assertTrue(adapted["comparison_validity"])
        self.assertIsInstance(adapted["video_windows"], list)
        baseline = plan_budget(bundle)
        verdict = evaluate_case(bundle, baseline)
        comparison_check = next(row for row in verdict["checks"] if row["name"] == "comparison_and_causal_validity")
        self.assertEqual(comparison_check["status"], "pass")
        self.assertIn("comparison_reference_grounded", {row["name"] for row in verdict["reasoning"]["checks"]})
        self.assertIsNotNone(validate_complete_plan(bundle, baseline, services))
        invalid = dict(baseline)
        invalid["allocations_json"] = [{"ad_variant_id": "fabricated-ad", "scope": {"scope_id": "fabricated-scope"}, "allocation_usd": 1}]
        self.assertIsNone(validate_complete_plan(bundle, invalid, services))

    def test_a_r04_experiment_quote_receives_rollout_baseline(self):
        from backend.repository import build_case_bundle
        from optimization.optimizer import plan_budget
        from evaluation.pipeline import build_backend_services
        bundle = build_case_bundle("case_138", DATASET)
        services = build_backend_services()
        baseline = plan_budget(bundle)
        result = _tool(bundle, "check_experiment_feasibility", {"proposal": {"control": "current", "treatment": "one edit"}}, services=services, rollout_plan=baseline)
        self.assertEqual(result["status"], "evaluated")
        facts = result["backend_result"]
        expected_spend = sum(row["allocation_usd"] for row in baseline["allocations_json"])
        self.assertEqual(facts["rollout_spend_usd"], expected_spend)
        self.assertIn("one_time_fee_usd", facts)
        self.assertIn("fits_deadline", facts)

    @unittest.skipUnless(os.environ.get("MARKETING_AGENT_FFMPEG"), "portable FFmpeg binary not configured")
    def test_configured_ffmpeg_decodes_real_frames_with_pts_and_dimensions(self):
        paths = sorted((DATASET / "media").rglob("*.mp4"))
        self.assertTrue(paths)
        meta = probe_video(paths[0])
        frames = extract_video_frames(paths[0], [0.0, meta["duration_seconds"] / 2, max(0, meta["duration_seconds"] - .08)])
        self.assertEqual(len(frames), 3)
        self.assertTrue(all(frame["width"] and frame["height"] for frame in frames))
        self.assertTrue(all(frame["data_url"].startswith("data:image/jpeg;base64,") for frame in frames))
        self.assertTrue(all(frame["requested_timestamp_seconds"] is not None for frame in frames))

    def test_real_bundle_media_paths_decode_image_and_report_video_metadata_only(self):
        from backend.repository import build_case_bundle
        from agent.model_client import MockModelClient
        image_bundle = build_case_bundle("case_02", DATASET)
        image_ad = next(ad for ad in image_bundle["ads"] if ad.get("media_paths_resolved"))
        image_result = _tool(image_bundle, "inspect_creative_asset", {"ad_id": image_ad["ad_id"], "asset_index": 0}, MockModelClient([{"observations": ["visible"]}]))
        self.assertEqual(image_result["media_type"], "image")
        self.assertTrue(image_result["observation"]["media_dimensions"]["width"] > 0)
        video_bundle = build_case_bundle("case_01", DATASET)
        video_ad = next(ad for ad in video_bundle["ads"] if any(path.lower().endswith(".mp4") for path in ad.get("media_paths_resolved", [])))
        with patch.dict(os.environ, {"MARKETING_AGENT_FFMPEG": ""}):
            video_result = _tool(video_bundle, "inspect_creative_asset", {"ad_id": video_ad["ad_id"], "asset_index": 0}, MockModelClient())
        self.assertEqual(video_result["status"], "metadata_only")
        self.assertFalse(video_result["metadata"]["decoded_frames"])
        self.assertEqual(video_result["delivery_window_status"], "not_delivery_scoped")

    @unittest.skipUnless(os.environ.get("MARKETING_AGENT_FFMPEG"), "portable FFmpeg binary not configured")
    def test_real_video_tool_passes_window_restricted_jpegs_to_vision_model(self):
        from backend.repository import build_case_bundle
        from agent.model_client import MockModelClient
        bundle = build_case_bundle("case_01", DATASET)
        delivered_ads = {str(row.get("ad_id")) for row in bundle["deliveries"]}
        ad = next(ad for ad in bundle["ads"] if str(ad.get("ad_id")) in delivered_ads and any(path.lower().endswith(".mp4") for path in ad.get("media_paths_resolved", [])))
        delivery = next(row for row in bundle["deliveries"] if str(row.get("ad_id")) == str(ad["ad_id"]))
        path = DATASET / next(Path(value) for value in ad["media_paths_resolved"] if value.lower().endswith(".mp4"))
        meta = probe_video(path)
        start, end = meta["duration_seconds"] * .2, meta["duration_seconds"] * .8
        bundle["video_windows"] = [{"delivery_id": delivery["delivery_id"], "window_start_seconds": start, "window_end_seconds": end}]
        client = MockModelClient([{"timestamped_observations": [], "sequence_summary": "sparse visual review", "confidence": "low", "limitations": ["audio not analyzed"]}])
        with tempfile.TemporaryDirectory() as cache_dir, patch.dict(os.environ, {"MARKETING_AGENT_CACHE_DIR": cache_dir}):
            result = _tool(bundle, "inspect_creative_asset", {"ad_id": ad["ad_id"], "asset_index": 0, "delivery_id": delivery["delivery_id"]}, client)
        self.assertEqual(result["media_type"], "video")
        observation = result["observation"]
        self.assertTrue(observation["source_frames_decoded"])
        self.assertTrue(observation["delivered_window_restricted"])
        self.assertEqual(observation["delivered_window_seconds"], [start, end])
        self.assertTrue(observation["extracted_frames"])
        image_blocks = [block for message in client.calls[0]["messages"] for block in message["content"] if isinstance(message.get("content"), list) and isinstance(block, dict) and block.get("type") == "image_url"]
        self.assertEqual(len(image_blocks), len(observation["extracted_frames"]))
        self.assertTrue(all(block["image_url"]["url"].startswith("data:image/jpeg;base64,") for block in image_blocks))
        self.assertTrue(all(start <= frame["frame_pts_seconds"] <= end for frame in observation["extracted_frames"]))
        self.assertEqual(observation["audio"]["status"], "not_requested")

    def test_offline_agent_preserves_all_numerical_fields_on_pinned_bundle(self):
        from backend.repository import build_case_bundle
        from optimization.optimizer import plan_budget
        from agent.model_client import MockModelClient
        bundle = build_case_bundle("case_01", DATASET); baseline = plan_budget(bundle)
        mock = MockModelClient([{"creative_recommendations_json": [], "comparisons_json": [], "evidence_refs_json": [], "rationale": baseline["rationale"]},
                                {"verdict": "pass", "severity": "none", "checks": [], "correction_instructions": []}])
        enriched = enrich_plan(bundle, baseline, mock)
        self.assertEqual(enriched["allocations_json"], baseline["allocations_json"])
        self.assertEqual(enriched["decision_metrics_json"], baseline["decision_metrics_json"])
        self.assertEqual(enriched["unallocated_budget_usd"], baseline["unallocated_budget_usd"])
        self.assertEqual(evaluate_reasoning(bundle, enriched, mock)["verdict"], "pass")

    def test_mock_benchmark_harness_runs_representative_sample_without_live_calls(self):
        from evaluation.benchmark import run_benchmark
        result = run_benchmark(case_ids=("case_01", "case_03", "case_27", "case_32", "case_33", "case_636"), dataset_dir=DATASET)
        report = result["reports"][0]
        self.assertEqual(result["mode"], "mock")
        self.assertEqual(report["summary"]["case_count"], 6)
        self.assertTrue(report["summary"]["mock_results_are_not_model_quality_scores"])
        self.assertTrue(all(row["numerical_verdict"] == "pass" for row in report["cases"]))

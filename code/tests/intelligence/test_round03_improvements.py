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
        )
        adapted = adapt_backend_bundle(source, services)
        self.assertEqual(adapted["candidate_evidence_by_pair"][("ad_1", "scope_1")], ["out_1", "sec_1"])
        self.assertEqual(adapted["comparison_results"]["cmp_1"]["arm_1"]["primary"]["status"], "confirmed")
        self.assertEqual(adapted["comparison_validity"]["cmp_1"], {"audit_flags": []})
        self.assertEqual(adapted["video_windows"][0], {"delivery_id": "delivery_1", "start_ms": 1000, "end_ms": 5000})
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

    def test_repair_cannot_change_allocations_without_backend_validator(self):
        bundle = _bundle(); plan = _plan(); invalid = {**plan, "evidence_refs_json": [{"source_id": "unknown", "detail": "bad"}]}
        proposal = {**plan, "allocations_json": [{"ad_variant_id": "ad_1", "scope": {"scope_id": "scope_1"}, "allocation_usd": 99}]}
        result, verdict = evaluate_with_repair(bundle, invalid, None, lambda *_: proposal)
        self.assertEqual(result["allocations_json"], invalid["allocations_json"])
        self.assertEqual(verdict["verdict"], "needs_review")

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


@unittest.skipUnless((ROOT / "code" / "backend" / "repository.py").is_file(), "pinned backend is loaded only in the combined snapshot")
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
                expected_arms = bundle.get("comparison_results", {}).get(bundle["ab_tests"][0]["comparison_id"], {})
                for row in analysis.get("arms", []):
                    self.assertEqual(row.get("metrics"), expected_arms.get(row["arm_id"]))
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
        video_result = _tool(video_bundle, "inspect_creative_asset", {"ad_id": video_ad["ad_id"], "asset_index": 0}, MockModelClient())
        self.assertEqual(video_result["status"], "metadata_only")
        self.assertFalse(video_result["metadata"]["decoded_frames"])
        self.assertEqual(video_result["delivery_window_status"], "not_delivery_scoped")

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

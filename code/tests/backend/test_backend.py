"""Contract, calculation, cutoff, optimizer, and validator checks."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))

from backend.repository import build_case_bundle
from contracts.output import OUTPUT_COLUMNS
from evaluation.numerical import validate_plan
from optimization.optimizer import plan_budget
from tests.backend.fixtures import make_bundle
from creative.media import encode_image


class NumericalBackendTests(unittest.TestCase):
    def test_plan_contract_and_mechanical_validation(self):
        bundle = make_bundle()
        plan = plan_budget(bundle)
        self.assertEqual(tuple(plan), OUTPUT_COLUMNS)
        self.assertEqual(plan["allocations_json"], [{"ad_variant_id": "ad_01", "scope": {"scope_id": "scope_1"}, "allocation_usd": 30}])
        self.assertEqual(plan["unallocated_budget_usd"], 70)
        verdict = validate_plan(bundle, plan)
        self.assertEqual(verdict["verdict"], "pass", verdict["errors"])

    def test_scope_cap_shared_by_multiple_ad_candidates(self):
        bundle = make_bundle(objective="max_confirmed_outcomes")
        second = deepcopy(bundle["ads"][0])
        second["ad_id"] = "ad_02"
        bundle["ads"].append(second)
        second_delivery = deepcopy(bundle["deliveries"][0])
        second_delivery.update(delivery_id="delivery_2", ad_id="ad_02")
        bundle["deliveries"].append(second_delivery)
        for table in ("outcomes", "secondary_metrics"):
            row = deepcopy(bundle[table][0])
            row["delivery_id"] = "delivery_2"
            row["report_id"] += "_2"
            bundle[table].append(row)
            bundle["evidence_refs"].append({"source_id": row["report_id"], "source_type": "synthetic", "detail": row["report_id"]})
        bundle["evidence_refs"].append({"source_id": "delivery_2", "source_type": "synthetic", "detail": "delivery_2"})
        plan = plan_budget(bundle)
        self.assertLessEqual(sum(x["allocation_usd"] for x in plan["allocations_json"]), 50)
        self.assertEqual(validate_plan(bundle, plan)["verdict"], "pass")

    def test_fulfillment_capacity_constrains_spend(self):
        bundle = make_bundle(objective="max_confirmed_outcomes")
        bundle["ad_limits"][0]["remaining_capacity"] = 2
        # Observed spend/outcome is $5, so the conservative spend estimate is $10.
        plan = plan_budget(bundle)
        self.assertEqual(plan["allocations_json"][0]["allocation_usd"], 10)
        self.assertEqual(validate_plan(bundle, plan)["verdict"], "pass")

    def test_ineligible_secondary_or_unsettled_outcomes_leave_budget_unspent(self):
        bundle = make_bundle()
        bundle["secondary_metrics"][0].update(numerator=3, denominator=20)
        self.assertEqual(plan_budget(bundle)["allocations_json"], [])
        bundle = make_bundle(count=None)
        self.assertEqual(plan_budget(bundle)["allocations_json"], [])

    def test_measured_zero_is_not_missing_and_cannot_support_cpo(self):
        bundle = make_bundle(count=0)
        plan = plan_budget(bundle)
        self.assertEqual(plan["allocations_json"], [])
        self.assertEqual(plan["unallocated_budget_usd"], 100)
        max_bundle = make_bundle(objective="max_confirmed_outcomes", count=0)
        self.assertEqual(plan_budget(max_bundle)["allocations_json"], [])

    def test_zero_denominator_secondary_is_unavailable(self):
        bundle = make_bundle(secondary_num=0, secondary_den=0)
        self.assertEqual(plan_budget(bundle)["allocations_json"], [])

    def test_signed_net_value_respects_explicit_incentive(self):
        bundle = make_bundle(objective="net_value")
        bundle["request"].update(incentive_cost_usd="2", question="Subtract the per-order incentive from $25 per order for ad_01.")
        metric = plan_budget(bundle)["decision_metrics_json"][0]
        self.assertEqual(metric["primary"]["value"], 72)
        self.assertEqual(validate_plan(bundle, plan_budget(bundle))["verdict"], "pass")

    def test_secondary_lower_bound_and_upper_bound(self):
        bundle = make_bundle()
        bundle["request"].update(secondary_operator=">=", secondary_limit_pct="5")
        bundle["secondary_metrics"][0].update(numerator=2, denominator=20)
        self.assertTrue(plan_budget(bundle)["allocations_json"])
        bundle["secondary_metrics"][0].update(numerator=0, denominator=20)
        self.assertEqual(plan_budget(bundle)["allocations_json"], [])

    def test_latest_report_snapshot_wins_without_duplicate_spend(self):
        bundle = make_bundle()
        old = deepcopy(bundle["outcomes"][0])
        old.update(report_id="outcome_report_old", count=2, reported_on="2026-01-03", is_latest=False)
        bundle["outcomes"].append(old)
        metric = plan_budget(bundle)["decision_metrics_json"][0]
        self.assertEqual(metric["primary"]["value"], 5)
        self.assertEqual(metric["primary"]["spend_usd"], 20)

    def test_peer_ads_are_never_allocated(self):
        bundle = make_bundle(objective="max_confirmed_outcomes")
        bundle["ads"].append({"ad_id": "peer_1", "campaign_id": "peer_campaign", "ad_source": "peer", "evidence_role": "comparison_arm"})
        plan = plan_budget(bundle)
        self.assertTrue(all(x["ad_variant_id"] != "peer_1" for x in plan["allocations_json"]))

    def test_invalid_evidence_reference_is_rejected(self):
        bundle = make_bundle()
        plan = plan_budget(bundle)
        plan["evidence_refs_json"].append({"source_id": "missing_record"})
        self.assertEqual(validate_plan(bundle, plan)["verdict"], "fail")

    def test_currency_rounding_never_exceeds_budget(self):
        bundle = make_bundle()
        bundle["request"]["budget_usd"] = "100.009"
        plan = plan_budget(bundle)
        self.assertLessEqual(sum(x["allocation_usd"] for x in plan["allocations_json"]), 100.00)
        self.assertEqual(plan["unallocated_budget_usd"], 70)

    def test_missing_outcome_evidence_does_not_become_zero(self):
        bundle = make_bundle()
        bundle["outcomes"] = []
        plan = plan_budget(bundle)
        self.assertEqual(plan["allocations_json"], [])
        self.assertIsNone(plan["decision_metrics_json"][0]["primary"]["value"])

    def test_future_reports_do_not_change_independent_validation(self):
        bundle = make_bundle()
        plan = plan_budget(bundle)
        future = deepcopy(bundle["outcomes"][0])
        future.update(report_id="future", count=100, reported_on="2026-01-11", is_latest=True)
        bundle["outcomes"].append(future)
        self.assertEqual(validate_plan(bundle, plan)["verdict"], "pass")

    def test_validator_rejects_uncited_or_over_budget_allocation(self):
        bundle = make_bundle()
        plan = plan_budget(bundle)
        plan["allocations_json"][0]["allocation_usd"] = 90
        result = validate_plan(bundle, plan)
        self.assertEqual(result["verdict"], "fail")
        self.assertTrue(any("cap" in error.lower() or "budget" in error.lower() for error in result["errors"]))

    def test_real_case_bundle_respects_as_of_cutoff(self):
        dataset = Path(__file__).resolve().parents[3] / "dataset"
        bundle = build_case_bundle("case_36", dataset)
        self.assertTrue(all(row.get("reported_on", "") <= bundle["as_of"] for row in bundle["outcomes"] + bundle["secondary_metrics"]))
        self.assertTrue(all(row.get("delivery_date", "") <= bundle["as_of"] for row in bundle["deliveries"] if row.get("evidence_role") == "case_scope"))
        self.assertEqual(validate_plan(bundle, plan_budget(bundle))["case_id"], "case_36")

    def test_campaign_brief_joins_by_explicit_id_when_brand_punctuation_differs(self):
        dataset = Path(__file__).resolve().parents[3] / "dataset"
        bundle = build_case_bundle("case_44", dataset)
        self.assertEqual(bundle["brief"]["campaign_id"], "campaign_11")
        self.assertEqual(bundle["brief"]["path"], "campaign_briefs/barnes-and-noble.md")
        self.assertIn("Sell Calico Critters", bundle["brief"]["text"])
        self.assertFalse(any(row.get("code") == "brief_mapping" for row in bundle["data_quality"]["warnings"]))

    def test_greedy_linear_allocation_matches_adversarial_optimum(self):
        bundle = make_bundle(objective="max_confirmed_outcomes")
        bundle["request"]["budget_usd"] = "40"
        bundle["scopes"][0]["max_spend_usd"] = "30"
        bundle["scopes"].append({"scope_id": "scope_2", "eligible": 1, "max_spend_usd": "10", "evidence_role": "case_scope"})
        delivery = deepcopy(bundle["deliveries"][0])
        delivery.update(delivery_id="delivery_2", scope_id="scope_2", spend_usd="20")
        bundle["deliveries"].append(delivery)
        for table, updates in (("outcomes", {"report_id": "outcome_report_2", "count": 2}), ("secondary_metrics", {"report_id": "secondary_report_2", "numerator": 1})):
            row = deepcopy(bundle[table][0])
            row.update(delivery_id="delivery_2", **updates)
            bundle[table].append(row)
        limit = deepcopy(bundle["ad_limits"][0])
        limit.update(limit_id="limit_2", scope_id="scope_2", max_spend_usd="10")
        bundle["ad_limits"].append(limit)
        plan = plan_budget(bundle)
        # Objective rates are linear in spend here; exact cent-grid enumeration
        # confirms filling the higher-rate cap before the lower-rate cap.
        self.assertEqual([(x["scope"]["scope_id"], x["allocation_usd"]) for x in plan["allocations_json"]], [("scope_1", 30), ("scope_2", 10)])

    def test_optional_pillow_image_resizing(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is an optional media dependency")
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.png"
            Image.new("RGB", (2400, 1200), color="blue").save(path)
            result = encode_image(path, max_side=800)
            import base64
            import io
            with Image.open(io.BytesIO(base64.b64decode(result["data_base64"]))) as resized:
                self.assertLessEqual(max(resized.size), 800)
                self.assertEqual(resized.size, (800, 400))
            self.assertTrue(result["resized"])

if __name__ == "__main__":
    unittest.main()

"""Preliminary numerical-only development runner.

The eventual agent will integrate the reasoning layer. This CLI deliberately
labels current plans as a development baseline and never edits the kickoff
template in dataset/output.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

from backend.repository import DatasetError, build_case_bundle
from contracts.output import OUTPUT_COLUMNS
from evaluation.numerical import validate_plan
from optimization.optimizer import plan_budget


def _read_cases(dataset_dir: Path, samples: bool) -> list[str]:
    name = "sample_marketing_requests.csv" if samples else "marketing_requests.csv"
    path = dataset_dir / name
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        cases = [row["case_id"] for row in csv.DictReader(handle)]
    if len(cases) != len(set(cases)):
        raise DatasetError(f"Duplicate case_id values in {name}")
    return cases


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
    parser = argparse.ArgumentParser(description="Run the numerical development baseline (not the complete AI agent).")
    parser.add_argument("--dataset-dir", default="dataset", help="Kickoff dataset directory (default: dataset).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case-id", help="Run one scored case and print its plan as JSON.")
    mode.add_argument("--samples", action="store_true", help="Run the 37 worked sample requests.")
    mode.add_argument("--all", action="store_true", help="Run all scored requests; requires --write-baseline and --output.")
    mode.add_argument("--check-all", action="store_true", help="Build, plan, and validate all scored requests without writing a CSV.")
    parser.add_argument("--output", help="Output path for baseline CSV; never point at dataset/output.csv.")
    parser.add_argument("--write-baseline", action="store_true", help="Explicitly permit writing the numerical-only baseline CSV.")
    parser.add_argument("--checkpoint", help="Optional JSONL checkpoint path for resumable batch runs.")
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parent.parent
    dataset_dir = _dataset_path(args.dataset_dir, repo_root)

    try:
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

"""Read-only, cutoff-aware access to the challenge CSV, Markdown, and SQLite data."""

from __future__ import annotations

import csv
import re
import sqlite3
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote


_DATABASES = {
    "case_scopes": ("case_scopes.sqlite", "case_scopes"),
    "ads": ("ads.sqlite", "ads"),
    "delivery_report": ("delivery_report.sqlite", "delivery_report"),
    "outcome_reports": ("outcome_reports.sqlite", "outcome_reports"),
    "secondary_reports": ("secondary_reports.sqlite", "secondary_reports"),
    "ad_limits": ("ad_limits.sqlite", "ad_limits"),
    "ab_tests": ("ab_tests.sqlite", "ab_tests"),
    "video_segment_metrics": ("video_segment_metrics.sqlite", "video_segment_metrics"),
}


class DatasetError(ValueError):
    """Raised when the supplied kickoff dataset is incomplete or inconsistent."""


def _dict_rows(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


class _Dataset:
    """Immutable in-memory snapshot backed by read-only SQLite connections."""

    def __init__(self, dataset_dir: Path) -> None:
        self.root = dataset_dir.resolve()
        request_files = ("marketing_requests.csv", "sample_marketing_requests.csv")
        self.requests: list[dict[str, str]] = []
        for filename in request_files:
            request_path = self.root / filename
            if not request_path.is_file():
                if filename == "marketing_requests.csv":
                    raise DatasetError(f"Missing marketing request file: {request_path}")
                continue
            with request_path.open("r", encoding="utf-8-sig", newline="") as handle:
                self.requests.extend(csv.DictReader(handle))
        self._requests_by_id: dict[str, dict[str, str]] = {}
        for row in self.requests:
            case_id = row.get("case_id", "")
            if not case_id or case_id in self._requests_by_id:
                raise DatasetError(f"Missing or duplicate request case_id: {case_id!r}")
            self._requests_by_id[case_id] = row

        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.readonly_modes: dict[str, bool] = {}
        for alias, (filename, table) in _DATABASES.items():
            path = self.root / filename
            if not path.is_file():
                raise DatasetError(f"Missing SQLite database: {path}")
            uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
            connection = sqlite3.connect(uri, uri=True)
            try:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA query_only=ON")
                self.readonly_modes[alias] = bool(connection.execute("PRAGMA query_only").fetchone()[0])
                self.tables[alias] = _dict_rows(connection.execute(f'SELECT * FROM "{table}"'))
            finally:
                connection.close()

        self.brief_paths = {p.stem: p for p in sorted((self.root / "campaign_briefs").glob("*.md"))}
        self.brief_paths_by_campaign: dict[str, list[Path]] = defaultdict(list)
        for path in self.brief_paths.values():
            text = path.read_text(encoding="utf-8")
            campaign_ids = set(re.findall(r"(?im)^\s*-\s*\*\*Campaign ID\*\*\s*`([^`]+)`", text))
            for brief_campaign_id in campaign_ids:
                self.brief_paths_by_campaign[brief_campaign_id].append(path)


@lru_cache(maxsize=4)
def _dataset_snapshot(dataset_dir: str) -> _Dataset:
    return _Dataset(Path(dataset_dir))


def _as_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _source(record: dict[str, Any], source_type: str, source_id: str, detail: str) -> dict[str, str]:
    return {"source_id": str(source_id), "source_type": source_type, "detail": detail}


def _slug_key(value: str) -> str:
    return "".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _latest_flags(
    rows: list[dict[str, Any]], key_fields: tuple[str, ...], as_of: date, date_field: str = "reported_on"
) -> list[dict[str, Any]]:
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for original in rows:
        row = dict(original)
        reported = _as_date(row.get(date_field))
        if reported is None or reported > as_of:
            continue
        row["is_latest"] = False
        row["status"] = "confirmed"
        groups[tuple(row.get(k) for k in key_fields)].append(row)
    for group in groups.values():
        group.sort(key=lambda row: (str(row.get(date_field) or ""), str(row.get("report_id") or "")))
        latest = group[-1]
        latest["is_latest"] = True
        if "count" in latest and latest.get("count") is None:
            settlement = _as_date(latest.get("settles_on"))
            latest["status"] = "pending" if settlement and settlement > as_of else "unavailable"
        elif "numerator" in latest:
            settlement = _as_date(latest.get("settles_on"))
            if latest.get("numerator") is None:
                latest["status"] = "pending" if settlement and settlement > as_of else "unavailable"
            elif latest.get("denominator") in (None, 0):
                latest["status"] = "unavailable"
            elif settlement and settlement > as_of:
                latest["status"] = "partial_window"
        for row in group:
            if row is latest:
                continue
            # Older snapshots remain available for audit but are not current.
            if "count" in row and row.get("count") is None:
                settlement = _as_date(row.get("settles_on"))
                row["status"] = "pending" if settlement and settlement > as_of else "unavailable"
            elif "numerator" in row:
                row["status"] = "pending" if row.get("numerator") is None else "confirmed"
    return [row for group in groups.values() for row in group]


def _resolve_brief(dataset: _Dataset, campaign_id: str, campaign_ads: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    warnings: list[dict[str, str]] = []
    brands = sorted({str(ad.get("brand") or "") for ad in campaign_ads if ad.get("ad_source") == "campaign" and ad.get("brand")})
    # The explicit campaign ID inside each brief is the authoritative join.
    # Brand-slug matching remains a fallback for older brief formats.
    candidates = list(dataset.brief_paths_by_campaign.get(str(campaign_id), []))
    if not candidates:
        for brand in brands:
            key = _slug_key(brand)
            candidates.extend(path for stem, path in dataset.brief_paths.items() if _slug_key(stem) == key)
        candidates = list(dict.fromkeys(candidates))
    if len(candidates) != 1:
        warnings.append({"code": "brief_mapping", "severity": "error", "message": f"Expected one brief for {campaign_id}; found {len(candidates)}."})
        return {"campaign_id": campaign_id, "brand": brands, "path": None, "text": None}, warnings
    path = candidates[0]
    return {
        "campaign_id": campaign_id,
        "brand": brands[0] if len(brands) == 1 else brands,
        "path": path.relative_to(dataset.root).as_posix(),
        "text": path.read_text(encoding="utf-8"),
    }, warnings


def _rows_for(records: list[dict[str, Any]], field: str, values: set[Any]) -> list[dict[str, Any]]:
    if not values:
        return []
    return [row for row in records if row.get(field) in values]


def build_case_bundle(case_id: str, dataset_dir: str | Path = "dataset") -> dict[str, Any]:
    """Return a JSON-compatible evidence bundle for one case, cutoff-filtered.

    SQLite is opened with ``mode=ro`` and ``query_only``. CSV and database
    source fields are preserved; derived fields are additive. Report rows
    published after this case's ``as_of`` are excluded before calculations.
    """
    dataset = _dataset_snapshot(str(Path(dataset_dir).resolve()))
    request = dataset._requests_by_id.get(str(case_id))
    if request is None:
        raise DatasetError(f"Unknown scored case_id: {case_id}")
    cutoff = _as_date(request.get("as_of"))
    if cutoff is None:
        raise DatasetError(f"Request {case_id} has an invalid as_of date")

    warnings: list[dict[str, str]] = []
    if not all(dataset.readonly_modes.values()):
        warnings.append({"code": "database_readonly", "severity": "error", "message": "A database was not opened query-only."})
    campaigns = [row for row in dataset.tables["ads"] if row.get("campaign_id") == request.get("campaign_id")]
    ads: list[dict[str, Any]] = []
    asset_root = (dataset.root / "media").resolve()
    for original in campaigns:
        ad = dict(original)
        paths = [p.strip().replace("\\", "/") for p in str(ad.get("media_path") or "").splitlines() if p.strip()]
        resolved: list[str] = []
        for media_path in paths:
            target = (dataset.root / media_path).resolve()
            if target == asset_root or asset_root in target.parents and target.is_file():
                resolved.append(media_path)
            else:
                warnings.append({"code": "media_path_missing", "severity": "warning", "message": f"Media path for {ad.get('ad_id')} is absent or outside dataset/media."})
        ad["media_paths"] = paths
        ad["media_paths_resolved"] = resolved
        ad["media_exists"] = len(paths) == len(resolved)
        ads.append(ad)

    brief, brief_warnings = _resolve_brief(dataset, str(request.get("campaign_id")), campaigns)
    warnings.extend(brief_warnings)
    scopes = [dict(row) for row in dataset.tables["case_scopes"] if row.get("case_id") == case_id]
    if not scopes:
        warnings.append({"code": "no_case_scopes", "severity": "error", "message": f"No scopes found for {case_id}."})
    for scope in scopes:
        scope["evidence_role"] = "case_scope"
        if scope.get("eligible") is None:
            warnings.append({"code": "eligibility_unknown", "severity": "warning", "message": f"Eligibility is unknown for {scope.get('scope_id')}."})

    scope_ids = {row.get("scope_id") for row in scopes}
    future_deliveries = [row for row in dataset.tables["delivery_report"] if row.get("scope_id") in scope_ids and (_as_date(row.get("delivery_date")) or date.max) > cutoff]
    case_deliveries = [dict(row, evidence_role="case_scope") for row in dataset.tables["delivery_report"] if row.get("scope_id") in scope_ids and (_as_date(row.get("delivery_date")) or date.max) <= cutoff]
    if future_deliveries:
        warnings.append({"code": "future_deliveries_excluded", "severity": "info", "message": f"Excluded {len(future_deliveries)} deliveries after as_of."})

    assignments = [row for row in dataset.tables["ab_tests"] if row.get("delivery_id") in {d.get("delivery_id") for d in case_deliveries} and (_as_date(row.get("reported_on")) or date.max) <= cutoff]
    comparisons = {row.get("comparison_id") for row in assignments}
    all_assignments = [dict(row, evidence_role="comparison_assignment") for row in dataset.tables["ab_tests"] if row.get("comparison_id") in comparisons and (_as_date(row.get("reported_on")) or date.max) <= cutoff]
    delivery_date_by_id = {row.get("delivery_id"): _as_date(row.get("delivery_date")) for row in dataset.tables["delivery_report"]}
    assignments_before_cutoff = [
        row for row in all_assignments
        if delivery_date_by_id.get(row.get("delivery_id")) is not None
        and delivery_date_by_id[row.get("delivery_id")] <= cutoff
    ]
    if len(assignments_before_cutoff) != len(all_assignments):
        warnings.append({"code": "future_or_missing_comparison_delivery_excluded", "severity": "info", "message": "Comparison assignments without a delivery on or before as_of were excluded."})
    all_assignments = assignments_before_cutoff
    relevant_delivery_ids = {d.get("delivery_id") for d in case_deliveries}
    relevant_delivery_ids.update(row.get("delivery_id") for row in all_assignments)
    relevant_delivery_ids.discard(None)
    delivery_by_id = {row["delivery_id"]: row for row in case_deliveries}
    companion_ids = relevant_delivery_ids - set(delivery_by_id)
    companions = [dict(row, evidence_role="comparison_arm") for row in dataset.tables["delivery_report"] if row.get("delivery_id") in companion_ids and (_as_date(row.get("delivery_date")) or date.max) <= cutoff]
    deliveries = case_deliveries + companions
    delivery_ids = {row.get("delivery_id") for row in deliveries}

    # Add the other comparison-arm scopes as context; they are not allocation candidates.
    scope_by_id = {row.get("scope_id"): row for row in scopes}
    extra_scope_ids = {row.get("scope_id") for row in deliveries} - scope_ids
    for row in dataset.tables["case_scopes"]:
        if row.get("scope_id") in extra_scope_ids:
            scope = dict(row, evidence_role="comparison_arm")
            scopes.append(scope)
            scope_by_id[row.get("scope_id")] = scope

    ads_by_id = {row.get("ad_id"): row for row in ads}
    extra_ad_ids = {row.get("ad_id") for row in deliveries} - set(ads_by_id)
    for original in dataset.tables["ads"]:
        if original.get("ad_id") in extra_ad_ids:
            ad = dict(original)
            ad["media_paths"] = [p.strip().replace("\\", "/") for p in str(ad.get("media_path") or "").splitlines() if p.strip()]
            ad["evidence_role"] = "comparison_arm"
            ads.append(ad)
            ads_by_id[ad.get("ad_id")] = ad

    outcomes = _latest_flags(_rows_for(dataset.tables["outcome_reports"], "delivery_id", delivery_ids), ("delivery_id", "event", "stage"), cutoff)
    secondary = _latest_flags(_rows_for(dataset.tables["secondary_reports"], "delivery_id", delivery_ids), ("delivery_id", "metric", "window_days"), cutoff)
    if len(outcomes) < len(_rows_for(dataset.tables["outcome_reports"], "delivery_id", delivery_ids)):
        warnings.append({"code": "future_outcome_reports_excluded", "severity": "info", "message": "Outcome reports published after as_of were excluded."})
    if len(secondary) < len(_rows_for(dataset.tables["secondary_reports"], "delivery_id", delivery_ids)):
        warnings.append({"code": "future_secondary_reports_excluded", "severity": "info", "message": "Secondary reports published after as_of were excluded."})

    limits = [dict(row) for row in dataset.tables["ad_limits"] if row.get("scope_id") in {s.get("scope_id") for s in scopes} and row.get("ad_id") in {a.get("ad_id") for a in ads} and (_as_date(row.get("reported_on")) or date.max) <= cutoff]
    for row in limits:
        row["status"] = "future_effective" if (_as_date(row.get("effective_on")) or date.min) > cutoff else "known"
    ab_tests = all_assignments
    video_segments = [dict(row) for row in dataset.tables["video_segment_metrics"] if row.get("delivery_id") in delivery_ids and (_as_date(row.get("reported_on")) or date.max) <= cutoff]

    evidence_refs: list[dict[str, str]] = [_source(request, "request", case_id, "Scored request and evidence cutoff.")]
    evidence_refs.append(_source(brief, "campaign_brief", str(request.get("campaign_id")), "Campaign brief."))
    for scope in scopes:
        evidence_refs.append(_source(scope, "scope", str(scope.get("scope_id")), "Market, audience, eligibility, and scope cap."))
    for ad in ads:
        evidence_refs.append(_source(ad, "ad", str(ad.get("ad_id")), "Ad catalog, source, copy/CTA, and media path."))
    for delivery in deliveries:
        evidence_refs.append(_source(delivery, "delivery", str(delivery.get("delivery_id")), "Delivery dimensions, engagement, spend, and date."))
    for row in outcomes:
        evidence_refs.append(_source(row, "outcome_report", str(row.get("report_id")), f"{row.get('event')} {row.get('stage')} snapshot."))
    for row in secondary:
        evidence_refs.append(_source(row, "secondary_report", str(row.get("report_id")), f"{row.get('metric')} metric snapshot."))
    for row in limits:
        evidence_refs.append(_source(row, "ad_limit", str(row.get("limit_id")), "Dated ad/scope spend or capacity limit."))
    for comparison_id in sorted(str(c) for c in comparisons if c):
        evidence_refs.append(_source({}, "comparison", comparison_id, "Completed A/B assignment and audit records."))
    for row in video_segments:
        evidence_refs.append(_source(row, "video_segment", str(row.get("segment_report_id")), "Timestamped video engagement."))

    # Referential checks are performed against the complete loaded source tables, not a join that multiplies spend.
    all_scopes = {row.get("scope_id") for row in dataset.tables["case_scopes"]}
    all_ads = {row.get("ad_id") for row in dataset.tables["ads"]}
    if any(d.get("scope_id") not in all_scopes for d in deliveries):
        warnings.append({"code": "delivery_scope_orphan", "severity": "error", "message": "A delivery scope_id has no scope record."})
    if any(d.get("ad_id") not in all_ads for d in deliveries):
        warnings.append({"code": "delivery_ad_orphan", "severity": "error", "message": "A delivery ad_id has no ad catalog record."})
    if any(scope.get("eligible") != 1 for scope in scopes if scope.get("evidence_role") == "case_scope"):
        warnings.append({"code": "ineligible_scopes_present", "severity": "info", "message": "Ineligible scopes are included for evaluation but cannot be funded."})

    data_quality = {
        "warnings": warnings,
        "source_record_counts": {
            "case_scopes": len(scopes), "ads": len(ads), "deliveries": len(deliveries),
            "outcomes": len(outcomes), "secondary_metrics": len(secondary), "ad_limits": len(limits),
            "ab_tests": len(ab_tests), "video_segments": len(video_segments),
        },
        "database_read_only": all(dataset.readonly_modes.values()),
        "cutoff": str(cutoff),
        "excluded_future_delivery_count": len(future_deliveries),
        "comparison_arm_delivery_ids": sorted(companion_ids),
    }
    bundle = {
        "case_id": str(case_id),
        "request": dict(request),
        "brief": brief,
        "as_of": str(cutoff),
        "scopes": scopes,
        "ads": ads,
        "deliveries": deliveries,
        "outcomes": outcomes,
        "secondary_metrics": secondary,
        "ad_limits": limits,
        "ab_tests": ab_tests,
        "video_segments": video_segments,
        "evidence_refs": evidence_refs,
        "data_quality": data_quality,
    }
    # Keep assignment/audit rows intact and add deterministic arm summaries.
    # Optional delivered windows are only forwarded when supplied explicitly by
    # a delivery record; segment bounds are not misrepresented as delivery bounds.
    from backend.analysis import calculate_all_comparison_metrics
    bundle["comparison_results"] = calculate_all_comparison_metrics(bundle)
    bundle["video_windows"] = [
        {"delivery_id": row.get("delivery_id"), "window_start_seconds": row.get("window_start_seconds"), "window_end_seconds": row.get("window_end_seconds"), "window_start_ms": row.get("window_start_ms"), "window_end_ms": row.get("window_end_ms")}
        for row in deliveries
        if any(row.get(key) is not None for key in ("window_start_seconds", "window_end_seconds", "window_start_ms", "window_end_ms"))
    ]
    return bundle


def clear_repository_cache() -> None:
    """Clear the immutable dataset snapshot cache (useful for isolated tests)."""
    _dataset_snapshot.cache_clear()

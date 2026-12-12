"""Placement and creative compatibility checks with explicit unknown states."""

from __future__ import annotations

from typing import Any


def evaluate_creative_eligibility(bundle: dict[str, Any], ad_id: str, scope_id: str) -> dict[str, Any]:
    ads = {str(row.get("ad_id")): row for row in bundle.get("ads", []) if isinstance(row, dict)}
    scopes = {str(row.get("scope_id")): row for row in bundle.get("scopes", []) if isinstance(row, dict)}
    request = bundle.get("request", {})
    ad = ads.get(str(ad_id))
    scope = scopes.get(str(scope_id))
    checks = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    if ad is None:
        add("ad_exists", "fail", "Ad ID is absent from this case bundle.")
    elif ad.get("ad_source") != "campaign" or ad.get("campaign_id") != request.get("campaign_id") or ad.get("evidence_role") == "comparison_arm":
        add("client_campaign_ad", "fail", "Only client campaign ads are eligible for rollout.")
    else:
        add("client_campaign_ad", "pass", "Ad belongs to the requested client campaign.")
    if scope is None or scope.get("evidence_role") != "case_scope" or scope.get("eligible") != 1:
        add("eligible_scope", "fail", "Scope is absent, contextual, or not marked eligible.")
    else:
        add("eligible_scope", "pass", "Scope is eligible for this request.")

    if ad is not None and scope is not None:
        for ad_key, scope_key in (("platform", "platform"), ("channel", "channel"), ("placement", "channel")):
            av, sv = ad.get(ad_key), scope.get(scope_key)
            if av not in (None, "") and sv not in (None, ""):
                add(f"{ad_key}_compatibility", "pass" if str(av).casefold() == str(sv).casefold() else "fail", f"Catalog ad {ad_key}={av!r}; eligible scope {scope_key}={sv!r}.")
        audience_language = scope.get("language")
        creative_language = ad.get("language") or ad.get("copy_language")
        if audience_language and creative_language:
            language_status = "pass" if str(audience_language).casefold() == str(creative_language).casefold() else "review"
            add("language_compatibility", language_status, "Language labels are available; a mismatch requires review of client restrictions and actual copy.")
        else:
            add("language_compatibility", "unknown", "Audience or creative language label is missing; the copy should be reviewed before launch.")
        media = ad.get("media_paths_resolved", ad.get("media_paths", []))
        add("media_availability", "pass" if media else "unknown", "At least one catalog-linked asset is available." if media else "No resolved media path; this does not by itself disqualify text-only inventory.")
    hard_fail = any(item["status"] == "fail" for item in checks)
    unknown = any(item["status"] in {"unknown", "review"} for item in checks)
    return {"ad_id": str(ad_id), "scope_id": str(scope_id), "status": "ineligible" if hard_fail else "review" if unknown else "eligible", "eligible": False if hard_fail else None if unknown else True, "checks": checks}

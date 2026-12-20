"""Auditable provider readiness assessment; not a claim of source truth."""

from __future__ import annotations

from typing import Any


WEIGHTS = {
    "provider_identity": 10.0,
    "instrument_mapping": 20.0,
    "quote_conventions": 20.0,
    "availability_semantics": 20.0,
    "market_data_quality": 30.0,
}


def assess_market_data_source(
    *,
    provider_id: str,
    source_dataset_id: str,
    instrument_mapping_verified: bool | None,
    quote_conventions_verified: bool | None,
    availability_semantics_verified: bool | None,
    quality_report: dict[str, Any],
) -> dict[str, Any]:
    """Score operational readiness using explicit attestations and measured quality.

    Unknown attestations are excluded from the weighted score and reduce coverage.
    This is not a vendor accuracy ranking: it does not infer that either source is
    correct, and cross-provider concordance remains a separate reconciliation result.
    """
    if not provider_id.strip() or not source_dataset_id.strip():
        identity = {"status": "fail", "score": 0.0, "reason": "provider_and_dataset_ids_required"}
    else:
        identity = {"status": "pass", "score": 100.0}

    def attestation(value: bool | None) -> dict[str, Any]:
        if value is None:
            return {"status": "unknown", "score": None}
        return {"status": "pass" if value else "fail", "score": 100.0 if value else 0.0}

    quality_status = quality_report.get("status")
    quality_score = quality_report.get("research_readiness_score")
    if quality_status not in {"ready", "review", "blocked"}:
        raise ValueError("quality_report must contain a recognized status")
    if quality_score is not None and not 0.0 <= float(quality_score) <= 100.0:
        raise ValueError("quality report readiness score must be between zero and 100")
    quality = {
        "status": "pass" if quality_status == "ready" else quality_status,
        "score": float(quality_score) if quality_score is not None else None,
        "quality_status": quality_status,
        "score_coverage_pct": quality_report.get("score_coverage_pct"),
    }

    dimensions = {
        "provider_identity": identity,
        "instrument_mapping": attestation(instrument_mapping_verified),
        "quote_conventions": attestation(quote_conventions_verified),
        "availability_semantics": attestation(availability_semantics_verified),
        "market_data_quality": quality,
    }
    known = [
        (WEIGHTS[name], item["score"])
        for name, item in dimensions.items()
        if item["score"] is not None
    ]
    covered_weight = sum(weight for weight, _ in known)
    score = (
        sum(weight * float(value) for weight, value in known) / covered_weight
        if covered_weight
        else None
    )
    if any(item["status"] in {"fail", "blocked"} for item in dimensions.values()):
        status = "blocked"
    elif all(item["status"] == "pass" for item in dimensions.values()):
        status = "ready_for_research_review"
    else:
        status = "review"

    return {
        "provider_id": provider_id.strip(),
        "source_dataset_id": source_dataset_id.strip(),
        "assessment_status": status,
        "readiness_score": round(score, 2) if score is not None else None,
        "score_coverage_pct": round(covered_weight, 2),
        "dimensions": dimensions,
        "interpretation": (
            "This assessment measures configured source-readiness controls, not source truth "
            "or predictive validity. Unknown controls are excluded from the score. "
            "Cross-source agreement must be assessed separately after instrument and quote "
            "conventions are verified."
        ),
    }

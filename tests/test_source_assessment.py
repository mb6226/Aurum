import pytest

from aurum.quantitative.source_assessment import assess_market_data_source


def quality(status="ready", score=98.0, coverage=100.0):
    return {
        "status": status,
        "research_readiness_score": score,
        "score_coverage_pct": coverage,
    }


def assess(**overrides):
    args = {
        "provider_id": "vendor_a",
        "source_dataset_id": "snapshot:abc123",
        "instrument_mapping_verified": True,
        "quote_conventions_verified": True,
        "availability_semantics_verified": True,
        "quality_report": quality(),
    }
    args.update(overrides)
    return assess_market_data_source(**args)


def test_source_assessment_ready_requires_all_controls_and_quality():
    result = assess()
    assert result["assessment_status"] == "ready_for_research_review"
    assert result["readiness_score"] == 100.0
    assert result["score_coverage_pct"] == 100.0


def test_unknown_controls_reduce_coverage_and_force_review():
    result = assess(
        quote_conventions_verified=None,
        availability_semantics_verified=None,
    )
    assert result["assessment_status"] == "review"
    assert result["score_coverage_pct"] == 60.0
    assert result["readiness_score"] == 100.0


def test_failed_instrument_mapping_blocks_source_assessment():
    result = assess(instrument_mapping_verified=False)
    assert result["assessment_status"] == "blocked"
    assert result["dimensions"]["instrument_mapping"]["score"] == 0.0


def test_non_ready_market_quality_prevents_ready_source_status():
    result = assess(quality_report=quality(status="review", score=91.0))
    assert result["assessment_status"] == "review"


def test_invalid_quality_report_is_rejected():
    with pytest.raises(ValueError, match="recognized status"):
        assess(quality_report=quality(status="unknown"))
    with pytest.raises(ValueError, match="between zero and 100"):
        assess(quality_report=quality(score=120.0))


def test_source_identity_is_required():
    result = assess(provider_id=" ", source_dataset_id="snapshot:abc123")
    assert result["assessment_status"] == "blocked"
    assert result["dimensions"]["provider_identity"]["status"] == "fail"

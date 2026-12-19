    assert summary["strict_pit_ready"] is False
    assert summary["non_pit_rows"] == 2


def test_source_availability_requires_explicit_semantics_to_be_pit_eligible() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=2, freq="min", tz="UTC"),
            "available_at": pd.date_range(
                "2026-01-01T00:01:00Z", periods=2, freq="min", tz="UTC"
            ),
        }
    )
    unverified = annotate_point_in_time_availability(frame)
    verified = annotate_point_in_time_availability(
        frame,
        source_availability_semantics=(
            "vendor publication timestamp documented in feed specification"
        ),
    )

    assert not unverified["pit_eligible"].any()
    assert verified["pit_eligible"].all()
    assert availability_quality_summary(verified)["strict_pit_ready"] is True


def test_availability_rejects_bad_source_timestamps_and_missing_configured_field() -> None:
    frame = pd.DataFrame(
        {
            "date": [pd.Timestamp("2026-01-01T00:00:00Z")],
            "available_at": [pd.Timestamp("2025-12-31T23:59:59Z")],
        }
    )

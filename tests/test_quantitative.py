"""Tests for point-in-time quantitative research primitives."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from aurum.quantitative.availability import (
    annotate_point_in_time_availability,
    availability_quality_summary,
)
from aurum.quantitative.research import (
    ExperimentConfig,
    HypothesisRegistry,
    correlation_matrix,
    descriptive_statistics,
    detect_return_anomalies,
    prepare_point_in_time_returns,
    rolling_volatility,
    stationarity_diagnostics,
)


def sample_prices() -> pd.DataFrame:
    timestamps = pd.date_range("2026-01-01", periods=100, freq="min", tz="UTC")
    close_a = [100.0 + index * 0.1 for index in range(100)]
    close_b = [200.0 + index * 0.2 for index in range(100)]
    return pd.DataFrame(
        [
            {
                "timestamp": timestamp,
                "available_at": timestamp + pd.Timedelta(minutes=1),
                "symbol": symbol,
                "close": close,
            }
            for symbol, values in (("AAA", close_a), ("BBB", close_b))
            for timestamp, close in zip(timestamps, values, strict=True)
        ]
    )


def test_point_in_time_returns_require_explicit_availability_and_preserve_it() -> None:
    frame = sample_prices()
    returns = prepare_point_in_time_returns(frame)

    first = returns.loc[returns["symbol"] == "AAA"].iloc[0]
    second = returns.loc[returns["symbol"] == "AAA"].iloc[1]
    assert pd.isna(first["return_1"])
    assert second["return_1"] == pytest.approx(0.001)
    assert second["return_available_at"] == second["available_at"]


def test_point_in_time_returns_reject_lookahead_and_duplicate_bars() -> None:
    frame = sample_prices()
    frame.loc[0, "available_at"] = frame.loc[0, "timestamp"] - pd.Timedelta(seconds=1)
    with pytest.raises(ValueError, match="available before"):
        prepare_point_in_time_returns(frame)

    frame = sample_prices()
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate"):
        prepare_point_in_time_returns(frame)


def test_quantitative_statistics_correlation_and_volatility() -> None:
    returns = prepare_point_in_time_returns(sample_prices())
    stats = descriptive_statistics(returns)
    corr = correlation_matrix(returns, minimum_overlap=30)
    vol = rolling_volatility(returns, window=10)

    assert stats["symbol"].tolist() == ["AAA", "BBB"]
    assert stats["observations"].tolist() == [99, 99]
    assert corr.loc["AAA", "BBB"] == pytest.approx(1.0)
    assert vol.loc[vol["symbol"] == "AAA", "volatility"].notna().sum() == 90


def test_anomaly_detection_uses_trailing_observations_only() -> None:
    frame = sample_prices()
    frame.loc[frame["symbol"] == "AAA", "close"] = [100.0 + index * 0.1 for index in range(100)]
    frame.loc[frame["symbol"] == "AAA", "close"] = frame.loc[
        frame["symbol"] == "AAA", "close"
    ].astype(float)
    last_aaa_index = frame.index[frame["symbol"] == "AAA"][-1]
    frame.loc[last_aaa_index, "close"] = 300.0
    returns = prepare_point_in_time_returns(frame)
    flagged = detect_return_anomalies(
        returns.loc[returns["symbol"] == "AAA"].reset_index(drop=True),
        window=20,
        threshold=4.5,
    )
    assert flagged.iloc[-1]["is_anomaly"]


def test_experiment_config_enforces_chronological_holdout() -> None:
    base = {
        "experiment_id": "hypothesis-001",
        "hypothesis": "Returns differ across two regimes",
        "markets": ["XAUUSD", "BTCUSD"],
        "start_at": "2025-01-01T00:00:00Z",
        "end_at": "2026-01-01T00:00:00Z",
        "train_end": "2025-09-01T00:00:00Z",
        "test_start": "2025-10-01T00:00:00Z",
        "data_snapshot_id": "snapshot-sha256",
        "code_version": "test-version",
    }
    config = ExperimentConfig.model_validate(base)
    assert config.lookback == 60

    invalid = {**base, "test_start": "2025-08-01T00:00:00Z"}
    with pytest.raises(ValueError, match="train_end"):
        ExperimentConfig.model_validate(invalid)


def test_hypothesis_registry_is_persistent_and_rejects_config_drift(tmp_path) -> None:
    config = ExperimentConfig(
        experiment_id="persisted-hypothesis",
        hypothesis="A deterministic test hypothesis",
        markets=["DJ30"],
        start_at=datetime(2025, 1, 1, tzinfo=UTC),
        end_at=datetime(2026, 1, 1, tzinfo=UTC),
        train_end=datetime(2025, 8, 1, tzinfo=UTC),
        test_start=datetime(2025, 9, 1, tzinfo=UTC),
        data_snapshot_id="snapshot-1",
        code_version="commit-1",
    )
    path = tmp_path / "hypotheses.sqlite"
    registry = HypothesisRegistry(path)
    registry.register(config)
    registry.record_result(config.experiment_id, {"p_value": 0.03, "observations": 100})

    restored = HypothesisRegistry(path).get(config.experiment_id)
    assert restored is not None
    assert restored["result"] == {"observations": 100, "p_value": 0.03}

    changed = config.model_copy(update={"lookback": 120})
    with pytest.raises(ValueError, match="different settings"):
        registry.register(changed)


def test_as_of_snapshot_uses_only_latest_revision_available_at_cutoff() -> None:
    frame = sample_prices().iloc[:4].copy()
    revised = frame.iloc[[0]].copy()
    revised["close"] = 150.0
    revised["available_at"] = revised["available_at"] + pd.Timedelta(minutes=10)
    combined = pd.concat([frame, revised], ignore_index=True)

    early = prepare_point_in_time_returns(combined, as_of="2026-01-01T00:05:00Z")
    later = prepare_point_in_time_returns(combined, as_of="2026-01-01T00:20:00Z")
    early_first = early.loc[early["symbol"] == "AAA"].iloc[0]
    later_first = later.loc[later["symbol"] == "AAA"].iloc[0]

    assert early_first["close"] == 100.0
    assert later_first["close"] == 150.0
    assert later_first["available_at"] == pd.Timestamp("2026-01-01T00:11:00Z")


def test_experiment_config_rejects_naive_timestamps() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ExperimentConfig(
            experiment_id="naive-time",
            hypothesis="Timezone validation",
            markets=["XAUUSD"],
            start_at=datetime(2025, 1, 1),
            end_at=datetime(2026, 1, 1),
            train_end=datetime(2025, 8, 1),
            test_start=datetime(2025, 9, 1),
            data_snapshot_id="snapshot",
            code_version="test",
        )


def test_adf_kpss_stationarity_diagnostics_return_both_test_results() -> None:
    rng = np.random.default_rng(42)
    returns = pd.DataFrame(
        {
            "symbol": ["DJ30"] * 500,
            "return_1": rng.normal(0.0, 0.01, size=500),
        }
    )

    result = stationarity_diagnostics(returns)

    assert result.loc[0, "symbol"] == "DJ30"
    assert result.loc[0, "observations"] == 500
    assert 0.0 <= result.loc[0, "adf_p_value"] <= 1.0
    assert 0.0 <= result.loc[0, "kpss_p_value"] <= 1.0
    assert result.loc[0, "interpretation"] in {
        "consistent_with_stationarity",
        "consistent_with_nonstationarity",
        "inconclusive_or_conflicting",
    }


def test_stationarity_diagnostics_reject_insufficient_or_constant_series() -> None:
    short = pd.DataFrame({"symbol": ["EURUSD"] * 10, "return_1": range(10)})
    with pytest.raises(ValueError, match="at least 50"):
        stationarity_diagnostics(short)

    constant = pd.DataFrame({"symbol": ["WTI"] * 60, "return_1": [0.0] * 60})
    with pytest.raises(ValueError, match="constant returns"):
        stationarity_diagnostics(constant)


def test_historical_availability_is_unknown_without_source_evidence() -> None:
    frame = pd.DataFrame(
        {"date": pd.date_range("2026-01-01", periods=2, freq="min", tz="UTC")}
    )
    annotated = annotate_point_in_time_availability(frame)
    summary = availability_quality_summary(annotated)

    assert annotated["available_at"].isna().all()
    assert annotated["availability_basis"].eq("unknown").all()
    assert not annotated["pit_eligible"].any()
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
    with pytest.raises(ValueError, match="before its timestamp"):
        annotate_point_in_time_availability(
            frame, source_availability_semantics="documented vendor timestamp"
        )
    with pytest.raises(ValueError, match="column.*absent"):
        annotate_point_in_time_availability(
            frame.drop(columns=["available_at"]),
            source_availability_semantics="documented vendor timestamp",
        )


def test_quantitative_returns_reject_unverified_availability_metadata() -> None:
    frame = sample_prices()
    frame["pit_eligible"] = False
    with pytest.raises(ValueError, match="not verified"):
        prepare_point_in_time_returns(frame)

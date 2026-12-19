"""Tests for HAC-robust point-in-time regime mean comparisons."""

import numpy as np
import pandas as pd
import pytest

from aurum.quantitative.regime_inference import regime_mean_comparison_tests


def regime_frame() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    count = 120
    timestamps = pd.date_range("2026-01-01", periods=count, freq="min", tz="UTC")
    regimes = np.array(["range"] * 60 + ["trend"] * 60)
    returns = np.concatenate(
        [rng.normal(0.0, 0.01, 60), rng.normal(0.004, 0.01, 60)]
    )
    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "symbol": ["BTCUSD"] * count,
            "return_1": returns,
            "return_available_at": timestamps + pd.Timedelta(minutes=1),
            "regime": regimes,
            "regime_available_at": timestamps,
        }
    )


def test_regime_mean_comparison_returns_hac_omnibus_and_pairwise_results() -> None:
    result = regime_mean_comparison_tests(
        regime_frame(),
        minimum_observations_per_regime=30,
        correction="holm",
    )

    assert list(result) == ["omnibus", "pairwise"]
    omnibus = result["omnibus"].iloc[0]
    pairwise = result["pairwise"].iloc[0]
    assert omnibus["test_method"] == "newey_west_hac_omnibus"
    assert omnibus["degrees_of_freedom"] == 1
    assert omnibus["observations"] == 120
    assert pairwise["test_method"] == "newey_west_hac_pairwise"
    assert pairwise["regime_a"] == "range"
    assert pairwise["regime_b"] == "trend"
    assert pairwise["hac_standard_error"] > 0
    assert 0 <= pairwise["adjusted_p_value"] <= 1


def test_regime_mean_comparison_rejects_lookahead_and_small_regimes() -> None:
    frame = regime_frame()
    frame.loc[0, "regime_available_at"] = (
        frame.loc[0, "return_available_at"] + pd.Timedelta(seconds=1)
    )

    with pytest.raises(ValueError, match="look-ahead"):
        regime_mean_comparison_tests(frame)

    with pytest.raises(ValueError, match="insufficient observations"):
        regime_mean_comparison_tests(regime_frame(), minimum_observations_per_regime=61)


def test_regime_mean_comparison_rejects_duplicate_timestamps_and_bad_lags() -> None:
    frame = regime_frame()
    frame.loc[1, "timestamp"] = frame.loc[0, "timestamp"]

    with pytest.raises(ValueError, match="duplicate"):
        regime_mean_comparison_tests(frame)

    with pytest.raises(ValueError, match="max_lags"):
        regime_mean_comparison_tests(regime_frame(), max_lags=120)

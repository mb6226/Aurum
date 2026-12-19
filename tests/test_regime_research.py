"""Tests for point-in-time regime-conditioned research summaries."""

import pandas as pd
import pytest

from aurum.quantitative.research import regime_conditioned_statistics


def sample_regime_returns() -> pd.DataFrame:
    timestamps = pd.date_range("2026-01-01", periods=8, freq="min", tz="UTC")
    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "symbol": ["BTCUSD"] * 8,
            "return_1": [-0.01, 0.02, -0.02, 0.01, 0.03, 0.04, 0.02, 0.01],
            "return_available_at": timestamps + pd.Timedelta(minutes=1),
            "regime": ["range"] * 4 + ["trend_up"] * 4,
            "regime_available_at": timestamps,
        }
    )


def test_regime_conditioned_statistics_summarize_each_market_regime() -> None:
    result = regime_conditioned_statistics(sample_regime_returns(), minimum_observations=4)

    assert result[["symbol", "regime"]].values.tolist() == [
        ["BTCUSD", "range"],
        ["BTCUSD", "trend_up"],
    ]
    assert result["observations"].tolist() == [4, 4]
    assert result["sufficient_observations"].tolist() == [True, True]
    assert result.loc[result["regime"] == "trend_up", "mean_return"].iloc[0] > 0


def test_regime_conditioned_statistics_reject_lookahead_labels() -> None:
    frame = sample_regime_returns()
    frame.loc[0, "regime_available_at"] = (
        frame.loc[0, "return_available_at"] + pd.Timedelta(seconds=1)
    )

    with pytest.raises(ValueError, match="look-ahead"):
        regime_conditioned_statistics(frame)


def test_regime_conditioned_statistics_marks_small_groups() -> None:
    result = regime_conditioned_statistics(sample_regime_returns(), minimum_observations=5)

    assert not result["sufficient_observations"].any()

"""Tests for Newey-West HAC mean-return inference."""

import numpy as np
import pandas as pd
import pytest

from aurum.quantitative.hypothesis import mean_return_hac_tests


def test_hac_mean_tests_report_robust_inference_and_adjust_p_values() -> None:
    rng = np.random.default_rng(42)
    series = []
    for symbol, drift in (("DJ30", 0.001), ("EURUSD", 0.0), ("WTI", -0.001)):
        noise = rng.normal(0.0, 0.01, 500)
        values = np.empty(500)
        values[0] = noise[0]
        for index in range(1, len(values)):
            values[index] = drift + 0.45 * values[index - 1] + noise[index]
        series.extend({"symbol": symbol, "return_1": value} for value in values)

    result = mean_return_hac_tests(pd.DataFrame(series), correction="holm")

    assert result["symbol"].tolist() == ["DJ30", "EURUSD", "WTI"]
    assert (result["hac_standard_error"] > 0).all()
    assert result["test_method"].eq("newey_west_hac").all()
    assert result["hac_max_lags"].eq(5).all()
    assert result["adjusted_p_value"].between(0.0, 1.0).all()
    assert (result["adjusted_p_value"] >= result["p_value"]).all()


def test_hac_mean_tests_support_one_sided_alternatives() -> None:
    frame = pd.DataFrame(
        {
            "symbol": ["BTCUSD"] * 100,
            "return_1": np.linspace(0.001, 0.02, 100),
        }
    )
    greater = mean_return_hac_tests(frame, alternative="greater")
    less = mean_return_hac_tests(frame, alternative="less")
    assert greater.loc[0, "p_value"] < less.loc[0, "p_value"]


def test_hac_mean_tests_validate_lags_samples_and_timestamps() -> None:
    frame = pd.DataFrame(
        {
            "symbol": ["XAUUSD"] * 40,
            "return_1": np.linspace(-0.01, 0.01, 40),
        }
    )
    with pytest.raises(ValueError, match="smaller than observations"):
        mean_return_hac_tests(frame, max_lags=40)

    frame["timestamp"] = pd.date_range("2026-01-01", periods=40, freq="min", tz="UTC")
    frame.loc[1, "timestamp"] = frame.loc[0, "timestamp"]
    with pytest.raises(ValueError, match="valid and unique"):
        mean_return_hac_tests(frame)

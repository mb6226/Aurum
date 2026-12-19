"""Tests for multiple-testing-aware quantitative hypothesis tests."""

import numpy as np
import pandas as pd
import pytest

from aurum.quantitative.hypothesis import mean_return_hypothesis_tests


def test_mean_return_tests_apply_fdr_adjustment_across_markets() -> None:
    rng = np.random.default_rng(2026)
    returns = pd.DataFrame(
        {
            "symbol": ["DJ30"] * 300 + ["EURUSD"] * 300 + ["WTI"] * 300,
            "return_1": np.concatenate(
                [
                    rng.normal(0.002, 0.01, 300),
                    rng.normal(0.0, 0.01, 300),
                    rng.normal(-0.002, 0.01, 300),
                ]
            ),
        }
    )

    result = mean_return_hypothesis_tests(returns, correction="fdr_bh")

    assert result["symbol"].tolist() == ["DJ30", "EURUSD", "WTI"]
    assert result["adjusted_p_value"].between(0.0, 1.0).all()
    assert (result["adjusted_p_value"] >= result["p_value"]).all()
    assert set(result["correction"]) == {"fdr_bh"}
    assert result.loc[result["symbol"] == "DJ30", "mean_difference"].iloc[0] > 0
    assert result.loc[result["symbol"] == "WTI", "mean_difference"].iloc[0] < 0


def test_mean_return_tests_validate_sample_and_correction() -> None:
    short = pd.DataFrame({"symbol": ["BTCUSD"] * 5, "return_1": range(5)})
    with pytest.raises(ValueError, match="at least 30"):
        mean_return_hypothesis_tests(short)

    valid = pd.DataFrame(
        {"symbol": ["BTCUSD"] * 40, "return_1": np.linspace(-0.01, 0.01, 40)}
    )
    with pytest.raises(ValueError, match="Unsupported multiple-testing"):
        mean_return_hypothesis_tests(valid, correction="invalid")  # type: ignore[arg-type]


def test_mean_return_tests_reject_constant_series() -> None:
    constant = pd.DataFrame({"symbol": ["XAUUSD"] * 40, "return_1": [0.0] * 40})
    with pytest.raises(ValueError, match="constant returns"):
        mean_return_hypothesis_tests(constant)

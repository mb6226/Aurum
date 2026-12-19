"""Multiple-testing-aware hypothesis tests for return samples."""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from scipy.stats import norm, ttest_1samp
from statsmodels.api import OLS
from statsmodels.stats.multitest import multipletests

CorrectionMethod = Literal["bonferroni", "holm", "fdr_bh", "fdr_by"]
Alternative = Literal["two-sided", "less", "greater"]


def mean_return_hypothesis_tests(
    returns: pd.DataFrame,
    *,
    null_mean: float = 0.0,
    alternative: Alternative = "two-sided",
    correction: CorrectionMethod = "fdr_bh",
    alpha: float = 0.05,
    minimum_observations: int = 30,
) -> pd.DataFrame:
    """Test per-market mean returns against a null and adjust the p-value family.

    Each market contributes one one-sample t-test against null_mean. The selected
    correction is applied across all markets with valid tests in this call.
    Results are inferential diagnostics, not trading signals.
    """
    if not np.isfinite(null_mean):
        raise ValueError("null_mean must be finite")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    if minimum_observations < 2:
        raise ValueError("minimum_observations must be at least 2")
    if correction not in {"bonferroni", "holm", "fdr_bh", "fdr_by"}:
        raise ValueError(f"Unsupported multiple-testing correction: {correction}")
    if alternative not in {"two-sided", "less", "greater"}:
        raise ValueError(f"Unsupported alternative hypothesis: {alternative}")
    if not {"symbol", "return_1"}.issubset(returns.columns):
        raise ValueError("Returns frame must contain symbol and return_1")

    rows: list[dict[str, float | int | str]] = []
    for symbol, group in returns.groupby("symbol", sort=True):
        values = pd.to_numeric(group["return_1"], errors="coerce").dropna().to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"Non-finite returns found for {symbol}")
        if len(values) < minimum_observations:
            raise ValueError(
                f"{symbol} has {len(values)} observations; "
                f"at least {minimum_observations} are required"
            )
        if np.ptp(values) == 0:
            raise ValueError(f"Mean-return test is undefined for constant returns: {symbol}")

        test = ttest_1samp(values, popmean=null_mean, alternative=alternative)
        rows.append(
            {
                "symbol": str(symbol),
                "observations": int(len(values)),
                "sample_mean": float(np.mean(values)),
                "null_mean": float(null_mean),
                "mean_difference": float(np.mean(values) - null_mean),
                "t_statistic": float(test.statistic),
                "p_value": float(test.pvalue),
            }
        )

    if not rows:
        raise ValueError("No market return samples were available for testing")

    adjusted = multipletests(
        [float(row["p_value"]) for row in rows],
        alpha=alpha,
        method=correction,
    )
    for row, adjusted_p, reject in zip(rows, adjusted[1], adjusted[0], strict=True):
        row["adjusted_p_value"] = float(adjusted_p)
        row["reject_null"] = bool(reject)
        row["alpha"] = float(alpha)
        row["correction"] = correction
        row["alternative"] = alternative
    return pd.DataFrame(rows)



def mean_return_hac_tests(
    returns: pd.DataFrame,
    *,
    null_mean: float = 0.0,
    alternative: Alternative = "two-sided",
    correction: CorrectionMethod = "fdr_bh",
    alpha: float = 0.05,
    minimum_observations: int = 30,
    max_lags: int | None = None,
) -> pd.DataFrame:
    """Test per-market means with Newey-West HAC standard errors.

    Observations are treated as an ordered, equally spaced sample sequence.
    HAC adjusts inference for heteroskedasticity and serial correlation up to
    max_lags; it does not repair irregular sampling, structural breaks, or
    nonstationarity. The selected p-value correction spans all markets here.
    """
    if not np.isfinite(null_mean):
        raise ValueError("null_mean must be finite")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    if minimum_observations < 3:
        raise ValueError("minimum_observations must be at least 3")
    if max_lags is not None and max_lags < 0:
        raise ValueError("max_lags must be non-negative")
    if correction not in {"bonferroni", "holm", "fdr_bh", "fdr_by"}:
        raise ValueError(f"Unsupported multiple-testing correction: {correction}")
    if alternative not in {"two-sided", "less", "greater"}:
        raise ValueError(f"Unsupported alternative hypothesis: {alternative}")
    if not {"symbol", "return_1"}.issubset(returns.columns):
        raise ValueError("Returns frame must contain symbol and return_1")

    rows: list[dict[str, float | int | str]] = []
    for symbol, group in returns.groupby("symbol", sort=True):
        if "timestamp" in group.columns:
            group = group.sort_values("timestamp", kind="stable")
            timestamps = pd.to_datetime(group["timestamp"], utc=True, errors="coerce")
            if timestamps.isna().any() or timestamps.duplicated().any():
                raise ValueError(f"{symbol} timestamps must be valid and unique")
        values = pd.to_numeric(group["return_1"], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"Non-finite returns found for {symbol}")
        count = len(values)
        if count < minimum_observations:
            raise ValueError(
                f"{symbol} has {count} observations; "
                f"at least {minimum_observations} are required"
            )
        if np.ptp(values) == 0:
            raise ValueError(f"Mean-return test is undefined for constant returns: {symbol}")

        lags = (
            max_lags
            if max_lags is not None
            else int(np.floor(4 * (count / 100) ** (2 / 9)))
        )
        if lags >= count:
            raise ValueError(f"max_lags must be smaller than observations for {symbol}")

        centered = values - null_mean
        model = OLS(centered, np.ones((count, 1))).fit()
        robust = model.get_robustcov_results(
            cov_type="HAC",
            maxlags=lags,
            use_correction=True,
            use_t=False,
        )
        statistic = float(robust.tvalues[0])
        if alternative == "two-sided":
            p_value = float(2 * norm.sf(abs(statistic)))
        elif alternative == "greater":
            p_value = float(norm.sf(statistic))
        else:
            p_value = float(norm.cdf(statistic))

        rows.append(
            {
                "symbol": str(symbol),
                "observations": count,
                "sample_mean": float(np.mean(values)),
                "null_mean": float(null_mean),
                "mean_difference": float(np.mean(values) - null_mean),
                "hac_standard_error": float(robust.bse[0]),
                "test_statistic": statistic,
                "p_value": p_value,
                "hac_max_lags": lags,
                "test_method": "newey_west_hac",
            }
        )

    if not rows:
        raise ValueError("No market return samples were available for testing")

    adjusted = multipletests(
        [float(row["p_value"]) for row in rows],
        alpha=alpha,
        method=correction,
    )
    for row, adjusted_p, reject in zip(rows, adjusted[1], adjusted[0], strict=True):
        row["adjusted_p_value"] = float(adjusted_p)
        row["reject_null"] = bool(reject)
        row["alpha"] = float(alpha)
        row["correction"] = correction
        row["alternative"] = alternative
    return pd.DataFrame(rows)

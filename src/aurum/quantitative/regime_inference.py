"""HAC-robust inferential comparisons across point-in-time market regimes."""

from __future__ import annotations

from itertools import combinations
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy.stats import chi2, norm
from statsmodels.api import OLS
from statsmodels.stats.multitest import multipletests

CorrectionMethod = Literal["bonferroni", "holm", "fdr_bh", "fdr_by"]


def regime_mean_comparison_tests(
    returns: pd.DataFrame,
    *,
    minimum_observations_per_regime: int = 30,
    alpha: float = 0.05,
    correction: CorrectionMethod = "fdr_bh",
    max_lags: int | None = None,
) -> dict[str, pd.DataFrame]:
    """Compare mean returns across externally supplied regimes using HAC inference.

    Fits an intercept plus regime indicators separately for each market. The
    omnibus Wald test evaluates equality of all regime means; pairwise contrasts
    estimate each difference. HAC covariance accounts for heteroskedasticity
    and serial correlation in the ordered row sequence, not irregular sampling.
    The omnibus correction spans markets; the pairwise correction spans every
    pair tested across all markets in this call.
    """
    required = {
        "timestamp",
        "symbol",
        "return_1",
        "return_available_at",
        "regime",
        "regime_available_at",
    }
    missing = sorted(required - set(returns.columns))
    if missing:
        raise ValueError(f"Regime comparison input is missing required columns: {missing}")
    if minimum_observations_per_regime < 3:
        raise ValueError("minimum_observations_per_regime must be at least 3")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    if correction not in {"bonferroni", "holm", "fdr_bh", "fdr_by"}:
        raise ValueError(f"Unsupported multiple-testing correction: {correction}")
    if max_lags is not None and max_lags < 0:
        raise ValueError("max_lags must be non-negative")

    data = returns[list(required)].copy()
    for column in ("timestamp", "return_available_at", "regime_available_at"):
        data[column] = pd.to_datetime(data[column], utc=True, errors="coerce")
    data["return_1"] = pd.to_numeric(data["return_1"], errors="coerce")
    if data.isna().any().any():
        raise ValueError("Regime comparison input contains missing or invalid values")
    if not np.isfinite(data["return_1"].to_numpy(dtype=float)).all():
        raise ValueError("Regime comparison input contains non-finite returns")
    if (data["regime_available_at"] > data["return_available_at"]).any():
        raise ValueError("Regime label became available after the return; look-ahead detected")
    if data.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Regime comparison input contains duplicate symbol/timestamp pairs")

    omnibus_rows: list[dict[str, Any]] = []
    pairwise_rows: list[dict[str, Any]] = []
    for symbol, group in data.groupby("symbol", sort=True):
        group = group.sort_values("timestamp", kind="stable")
        regimes = sorted(group["regime"].astype(str).unique())
        if len(regimes) < 2:
            raise ValueError(f"{symbol} must contain at least two distinct regimes")
        counts = group["regime"].astype(str).value_counts()
        insufficient = counts[counts < minimum_observations_per_regime]
        if not insufficient.empty:
            raise ValueError(
                f"{symbol} has insufficient observations for regimes: "
                f"{insufficient.to_dict()}"
            )

        values = group["return_1"].to_numpy(dtype=float)
        if np.ptp(values) == 0:
            raise ValueError(f"Regime comparison is undefined for constant returns: {symbol}")
        labels = group["regime"].astype(str).to_numpy()
        design = np.column_stack(
            [np.ones(len(labels))]
            + [(labels == regime).astype(float) for regime in regimes[1:]]
        )
        lags = (
            max_lags
            if max_lags is not None
            else int(np.floor(4 * (len(values) / 100) ** (2 / 9)))
        )
        if lags >= len(values):
            raise ValueError(f"max_lags must be smaller than observations for {symbol}")

        fitted = OLS(values, design).fit()
        robust = fitted.get_robustcov_results(
            cov_type="HAC",
            maxlags=lags,
            use_correction=True,
            use_t=False,
        )
        coefficients = np.asarray(robust.params, dtype=float)
        covariance = np.asarray(robust.cov_params(), dtype=float)
        tested_coefficients = coefficients[1:]
        tested_covariance = covariance[1:, 1:]
        try:
            statistic = float(
                tested_coefficients
                @ np.linalg.solve(tested_covariance, tested_coefficients)
            )
        except np.linalg.LinAlgError as exc:
            raise ValueError(f"HAC covariance is singular for {symbol}") from exc
        degrees = len(regimes) - 1
        omnibus_rows.append(
            {
                "symbol": str(symbol),
                "observations": int(len(values)),
                "regimes": regimes,
                "regime_counts": {str(key): int(value) for key, value in counts.items()},
                "wald_chi2": statistic,
                "degrees_of_freedom": degrees,
                "p_value": float(chi2.sf(statistic, degrees)),
                "hac_max_lags": lags,
                "test_method": "newey_west_hac_omnibus",
            }
        )

        def mean_design(regime: str, all_regimes: list[str] = regimes) -> np.ndarray:
            return np.asarray([1.0] + [float(regime == item) for item in all_regimes[1:]])

        for first, second in combinations(regimes, 2):
            contrast = mean_design(first) - mean_design(second)
            difference = float(contrast @ coefficients)
            variance = float(contrast @ covariance @ contrast)
            if not np.isfinite(variance) or variance <= 0:
                raise ValueError(f"Invalid HAC contrast variance for {symbol}: {first} vs {second}")
            standard_error = float(np.sqrt(variance))
            z_score = difference / standard_error
            pairwise_rows.append(
                {
                    "symbol": str(symbol),
                    "regime_a": first,
                    "regime_b": second,
                    "mean_difference_a_minus_b": difference,
                    "hac_standard_error": standard_error,
                    "test_statistic": float(z_score),
                    "p_value": float(2 * norm.sf(abs(z_score))),
                    "hac_max_lags": lags,
                    "test_method": "newey_west_hac_pairwise",
                }
            )

    if not omnibus_rows:
        raise ValueError("No market regime samples were available for testing")

    omnibus_adjusted = multipletests(
        [row["p_value"] for row in omnibus_rows], alpha=alpha, method=correction
    )
    for row, adjusted_p, reject in zip(
        omnibus_rows, omnibus_adjusted[1], omnibus_adjusted[0], strict=True
    ):
        row["adjusted_p_value"] = float(adjusted_p)
        row["reject_equal_means"] = bool(reject)
        row["alpha"] = float(alpha)
        row["correction"] = correction

    pairwise_adjusted = multipletests(
        [row["p_value"] for row in pairwise_rows], alpha=alpha, method=correction
    )
    for row, adjusted_p, reject in zip(
        pairwise_rows, pairwise_adjusted[1], pairwise_adjusted[0], strict=True
    ):
        row["adjusted_p_value"] = float(adjusted_p)
        row["reject_equal_means"] = bool(reject)
        row["alpha"] = float(alpha)
        row["correction"] = correction

    return {
        "omnibus": pd.DataFrame(omnibus_rows),
        "pairwise": pd.DataFrame(pairwise_rows),
    }

"""Deterministic, point-in-time quantitative research primitives for Phase B."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from aurum.agents.contracts import StrictModel


class ExperimentConfig(StrictModel):
    """Reproducible hypothesis experiment specification."""

    experiment_id: str
    hypothesis: str
    markets: list[str] = Field(min_length=1)
    start_at: datetime
    end_at: datetime
    train_end: datetime
    test_start: datetime
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    lookback: int = Field(default=60, ge=2)
    minimum_observations: int = Field(default=30, ge=2)
    data_snapshot_id: str
    code_version: str

    @model_validator(mode="after")
    def validate_experiment_window(self) -> ExperimentConfig:
        if len(set(market.upper() for market in self.markets)) != len(self.markets):
            raise ValueError("Experiment markets must be unique")
        timestamps = (self.start_at, self.end_at, self.train_end, self.test_start, self.created_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise ValueError("All experiment timestamps must be timezone-aware")
        if not (self.start_at < self.train_end < self.test_start <= self.end_at):
            raise ValueError(
                "Experiment windows must satisfy start_at < train_end < test_start <= end_at"
            )
        return self


def prepare_point_in_time_returns(
    frame: pd.DataFrame,
    *,
    as_of: datetime | str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Normalize close prices and calculate returns with explicit availability times.

    The caller must provide when each observation became available. The engine
    deliberately refuses to infer availability from the bar timestamp.
    """
    data = frame.copy()
    data.columns = [str(column).strip().lower() for column in data.columns]
    aliases = {"date": "timestamp", "datetime": "timestamp", "timestamp_utc": "timestamp"}
    for source, target in aliases.items():
        if source in data.columns and target not in data.columns:
            data = data.rename(columns={source: target})
            break
    required = {"timestamp", "available_at", "symbol", "close"}
    missing = sorted(required - set(data.columns))
    if missing:
        raise ValueError(f"Point-in-time dataset is missing required columns: {missing}")

    data["timestamp"] = pd.to_datetime(data["timestamp"], utc=True, errors="coerce")
    data["available_at"] = pd.to_datetime(data["available_at"], utc=True, errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")
    if "pit_eligible" in data.columns and not data["pit_eligible"].fillna(False).all():
        raise ValueError(
            "Point-in-time dataset contains availability timestamps that are not verified"
        )
    if data[list(required)].isna().any().any():
        raise ValueError("Point-in-time dataset contains invalid required values")
    if (data["close"] <= 0).any():
        raise ValueError("Close prices must be positive")
    if (data["available_at"] < data["timestamp"]).any():
        raise ValueError("An observation cannot be available before its timestamp")
    data["symbol"] = data["symbol"].astype(str).str.upper()
    if as_of is not None:
        cutoff = pd.to_datetime(as_of, utc=True, errors="coerce")
        if pd.isna(cutoff):
            raise ValueError("as_of must be a valid timestamp")
        data = data.loc[data["available_at"] <= cutoff].copy()
        if data.duplicated(["symbol", "timestamp", "available_at"]).any():
            raise ValueError("Duplicate symbol/timestamp/version observations are not permitted")
        data = data.sort_values(["symbol", "timestamp", "available_at"]).drop_duplicates(
            ["symbol", "timestamp"], keep="last"
        )
    elif data.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Duplicate symbol/timestamp observations are not permitted")
    data = data.sort_values(["symbol", "timestamp"]).reset_index(drop=True)

    grouped = data.groupby("symbol", sort=False)
    previous_close = grouped["close"].shift(1)
    previous_available = grouped["available_at"].shift(1)
    data["return_1"] = data["close"].div(previous_close).sub(1.0)
    data["return_available_at"] = data["available_at"]
    has_previous = previous_available.notna()
    latest_availability = np.maximum(
        data.loc[has_previous, "available_at"].astype("int64"),
        previous_available.loc[has_previous].astype("int64"),
    )
    data.loc[has_previous, "return_available_at"] = pd.to_datetime(
        latest_availability,
        utc=True,
    )
    return data


def descriptive_statistics(returns: pd.DataFrame) -> pd.DataFrame:
    """Return per-market descriptive statistics without annualization assumptions."""
    if not {"symbol", "return_1"}.issubset(returns.columns):
        raise ValueError("Returns frame must contain symbol and return_1")
    rows: list[dict[str, Any]] = []
    for symbol, group in returns.groupby("symbol", sort=True):
        values = pd.to_numeric(group["return_1"], errors="coerce").dropna()
        rows.append(
            {
                "symbol": str(symbol),
                "observations": int(values.size),
                "mean": float(values.mean()) if not values.empty else None,
                "std": float(values.std(ddof=1)) if values.size > 1 else None,
                "median": float(values.median()) if not values.empty else None,
                "skew": float(values.skew()) if values.size > 2 else None,
                "kurtosis": float(values.kurt()) if values.size > 3 else None,
                "minimum": float(values.min()) if not values.empty else None,
                "maximum": float(values.max()) if not values.empty else None,
            }
        )
    return pd.DataFrame(rows)


def correlation_matrix(returns: pd.DataFrame, minimum_overlap: int = 30) -> pd.DataFrame:
    """Calculate timestamp-aligned pairwise return correlations."""
    if minimum_overlap < 2:
        raise ValueError("minimum_overlap must be at least 2")
    required = {"timestamp", "symbol", "return_1"}
    if not required.issubset(returns.columns):
        raise ValueError(f"Returns frame must contain {sorted(required)}")
    if returns.duplicated(["timestamp", "symbol"]).any():
        raise ValueError("Correlation input contains duplicate timestamp/symbol pairs")
    panel = returns.pivot(index="timestamp", columns="symbol", values="return_1")
    return panel.corr(min_periods=minimum_overlap)


def rolling_volatility(returns: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Calculate trailing per-market return volatility using only current/past bars."""
    if window < 2:
        raise ValueError("window must be at least 2")
    required = {"symbol", "return_1"}
    if not required.issubset(returns.columns):
        raise ValueError(f"Returns frame must contain {sorted(required)}")
    result = returns.copy()
    result["volatility"] = result.groupby("symbol", sort=False)["return_1"].transform(
        lambda values: values.rolling(window, min_periods=window).std()
    )
    return result


def detect_return_anomalies(
    returns: pd.DataFrame,
    window: int = 60,
    threshold: float = 4.5,
) -> pd.DataFrame:
    """Flag robust return outliers against a trailing baseline excluding the current bar."""
    if window < 5:
        raise ValueError("window must be at least 5")
    if threshold <= 0:
        raise ValueError("threshold must be positive")
    required = {"symbol", "return_1"}
    if not required.issubset(returns.columns):
        raise ValueError(f"Returns frame must contain {sorted(required)}")
    result = returns.copy()
    grouped = result.groupby("symbol", sort=False)["return_1"]
    baseline = grouped.transform(
        lambda values: values.shift(1).rolling(window, min_periods=window).median()
    )
    mad = grouped.transform(
        lambda values: (
            values.shift(1)
            .rolling(window, min_periods=window)
            .apply(
                lambda sample: float(np.median(np.abs(sample - np.median(sample)))),
                raw=True,
            )
        )
    )
    deviation = (result["return_1"] - baseline).abs()
    scale = 1.4826 * mad
    robust_score = deviation.div(scale.where(scale > 0))
    zero_scale_outlier = scale.eq(0) & deviation.gt(0)
    result["robust_z_score"] = robust_score.mask(zero_scale_outlier, np.inf)
    result["robust_z_score"] = result["robust_z_score"].mask(
        scale.eq(0) & deviation.eq(0),
        0.0,
    )
    result["is_anomaly"] = result["robust_z_score"].abs().gt(threshold).fillna(False)
    return result


def regime_conditioned_statistics(
    returns: pd.DataFrame,
    *,
    minimum_observations: int = 30,
) -> pd.DataFrame:
    """Summarize return behavior by externally supplied, point-in-time regime labels."""
    if minimum_observations < 2:
        raise ValueError("minimum_observations must be at least 2")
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
        raise ValueError(f"Regime research input is missing required columns: {missing}")

    data = returns[list(required)].copy()
    data["timestamp"] = pd.to_datetime(data["timestamp"], utc=True, errors="coerce")
    data["return_available_at"] = pd.to_datetime(
        data["return_available_at"], utc=True, errors="coerce"
    )
    data["regime_available_at"] = pd.to_datetime(
        data["regime_available_at"], utc=True, errors="coerce"
    )
    data["return_1"] = pd.to_numeric(data["return_1"], errors="coerce")
    if data.isna().any().any():
        raise ValueError("Regime research input contains missing or invalid values")
    if not np.isfinite(data["return_1"].to_numpy(dtype=float)).all():
        raise ValueError("Regime research input contains non-finite returns")
    if (data["regime_available_at"] > data["return_available_at"]).any():
        raise ValueError("Regime label became available after the return; look-ahead detected")
    if data.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Regime research input contains duplicate symbol/timestamp pairs")

    rows: list[dict[str, Any]] = []
    for (symbol, regime), group in data.groupby(["symbol", "regime"], sort=True):
        values = group["return_1"].to_numpy(dtype=float)
        rows.append(
            {
                "symbol": str(symbol),
                "regime": str(regime),
                "observations": int(len(values)),
                "sufficient_observations": bool(len(values) >= minimum_observations),
                "mean_return": float(np.mean(values)),
                "std_return": float(np.std(values, ddof=1)) if len(values) > 1 else None,
                "median_return": float(np.median(values)),
                "q05_return": float(np.quantile(values, 0.05)),
                "q95_return": float(np.quantile(values, 0.95)),
                "first_timestamp": group["timestamp"].min(),
                "last_timestamp": group["timestamp"].max(),
            }
        )
    return pd.DataFrame(rows)


def stationarity_diagnostics(
    returns: pd.DataFrame,
    *,
    minimum_observations: int = 50,
    alpha: float = 0.05,
) -> pd.DataFrame:
    """Run complementary ADF and KPSS tests on each market's return series.

    ADF tests the unit-root null; KPSS tests the level-stationarity null.
    Their joint interpretation is deliberately conservative. These tests are
    diagnostics, not proof of stationarity or a guarantee of model validity.
    """
    import warnings

    from statsmodels.tsa.stattools import adfuller, kpss

    if minimum_observations < 20:
        raise ValueError("minimum_observations must be at least 20")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    if not {"symbol", "return_1"}.issubset(returns.columns):
        raise ValueError("Returns frame must contain symbol and return_1")

    rows: list[dict[str, Any]] = []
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
            raise ValueError(f"Stationarity tests are undefined for constant returns: {symbol}")

        adf_result = adfuller(values, regression="c", autolag="AIC")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            kpss_result = kpss(values, regression="c", nlags="auto")

        adf_rejects_unit_root = bool(adf_result[1] < alpha)
        kpss_rejects_stationarity = bool(kpss_result[1] < alpha)
        if adf_rejects_unit_root and not kpss_rejects_stationarity:
            interpretation = "consistent_with_stationarity"
        elif not adf_rejects_unit_root and kpss_rejects_stationarity:
            interpretation = "consistent_with_nonstationarity"
        else:
            interpretation = "inconclusive_or_conflicting"

        rows.append(
            {
                "symbol": str(symbol),
                "observations": int(len(values)),
                "adf_statistic": float(adf_result[0]),
                "adf_p_value": float(adf_result[1]),
                "adf_lags": int(adf_result[2]),
                "adf_rejects_unit_root": adf_rejects_unit_root,
                "kpss_statistic": float(kpss_result[0]),
                "kpss_p_value": float(kpss_result[1]),
                "kpss_lags": int(kpss_result[2]),
                "kpss_rejects_stationarity": kpss_rejects_stationarity,
                "alpha": alpha,
                "interpretation": interpretation,
            }
        )
    return pd.DataFrame(rows)


class HypothesisRegistry:
    """SQLite registry for immutable experiment specifications and recorded results."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS experiments (
                    experiment_id TEXT PRIMARY KEY,
                    config_json TEXT NOT NULL,
                    result_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )

    def register(self, config: ExperimentConfig) -> None:
        """Register a config once; reusing an ID with different settings is rejected."""
        serialized = config.model_dump_json()
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT config_json FROM experiments WHERE experiment_id = ?",
                (config.experiment_id,),
            ).fetchone()
            if row:
                if row[0] != serialized:
                    raise ValueError("Experiment ID is already registered with different settings")
                return
            connection.execute(
                """
                INSERT INTO experiments (experiment_id, config_json, created_at)
                VALUES (?, ?, ?)
                """,
                (config.experiment_id, serialized, config.created_at.isoformat()),
            )

    def record_result(self, experiment_id: str, result: dict[str, Any]) -> None:
        """Attach a JSON-serializable result to a previously registered experiment."""
        serialized = json.dumps(result, sort_keys=True, default=str)
        with sqlite3.connect(self.path) as connection:
            cursor = connection.execute(
                "UPDATE experiments SET result_json = ? WHERE experiment_id = ?",
                (serialized, experiment_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Unknown experiment: {experiment_id}")

    def get(self, experiment_id: str) -> dict[str, Any] | None:
        """Read a registered experiment and its optional result."""
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT config_json, result_json
                FROM experiments WHERE experiment_id = ?
                """,
                (experiment_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "config": json.loads(row[0]),
            "result": json.loads(row[1]) if row[1] else None,
        }

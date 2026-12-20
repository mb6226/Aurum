import pandas as pd
import pytest

from aurum.quantitative.reconciliation import reconcile_market_data


def candles() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["EURUSD", "EURUSD", "BTCUSD"],
            "date": pd.to_datetime(
                [
                    "2026-01-05T09:00:00Z",
                    "2026-01-05T09:01:00Z",
                    "2026-01-05T09:00:00Z",
                ],
                utc=True,
            ),
            "open": [1.1, 1.2, 90000.0],
            "high": [1.2, 1.3, 90100.0],
            "low": [1.0, 1.1, 89900.0],
            "close": [1.15, 1.25, 90050.0],
            "volume": [10.0, 11.0, 12.0],
        }
    )


def test_reconciliation_identifies_missing_and_changed_observations() -> None:
    left = candles()
    right = candles().iloc[[0, 2]].copy()
    right.loc[right["symbol"] == "BTCUSD", "close"] = 90051.0
    result = reconcile_market_data(
        left,
        right,
        left_snapshot_id="sha256:left",
        right_snapshot_id="sha256:right",
    )
    summary = result["summary"]
    assert summary["matched_unique_keys"] == 2
    assert summary["missing_on_right"] == 1
    assert summary["mismatch_rows"] == 1
    assert summary["field_mismatch_counts"] == {"close": 1}
    categories = {item["category"] for item in result["exceptions"]}
    assert categories == {"missing_on_right", "value_mismatch"}


def test_reconciliation_applies_explicit_field_tolerances() -> None:
    left = candles().iloc[[0]].copy()
    right = left.copy()
    right.loc[0, "close"] += 0.00001
    result = reconcile_market_data(
        left,
        right,
        left_snapshot_id="left",
        right_snapshot_id="right",
        price_absolute_tolerance=0.0001,
    )
    assert result["summary"]["within_tolerance_rows"] == 1
    assert result["summary"]["mismatch_rows"] == 0


def test_reconciliation_excludes_ambiguous_duplicate_keys() -> None:
    left = pd.concat([candles().iloc[[0]], candles().iloc[[0]]], ignore_index=True)
    right = candles().iloc[[0]].copy()
    result = reconcile_market_data(
        left,
        right,
        left_snapshot_id="left",
        right_snapshot_id="right",
    )
    assert result["summary"]["left_duplicate_keys"] == 1
    assert result["summary"]["ambiguous_duplicate_keys"] == 1
    assert result["summary"]["matched_unique_keys"] == 0
    assert result["exceptions"][0]["category"] == "duplicate_key_left"


def test_reconciliation_reports_non_finite_values_without_imputation() -> None:
    left = candles().iloc[[0]].copy()
    right = left.copy()
    right.loc[0, "volume"] = float("nan")
    result = reconcile_market_data(
        left,
        right,
        left_snapshot_id="left",
        right_snapshot_id="right",
    )
    exception = result["exceptions"][0]
    assert exception["category"] == "value_mismatch"
    assert exception["field_differences"][0]["category"] == "missing_or_non_finite_value"


def test_reconciliation_validates_tolerances_and_snapshot_ids() -> None:
    left = candles()
    with pytest.raises(ValueError, match="different"):
        reconcile_market_data(
            left,
            left,
            left_snapshot_id="same",
            right_snapshot_id="same",
        )
    with pytest.raises(ValueError, match="finite and non-negative"):
        reconcile_market_data(
            left,
            left,
            left_snapshot_id="one",
            right_snapshot_id="two",
            price_absolute_tolerance=-0.1,
        )



def test_reconciliation_counts_invalid_key_rows_once() -> None:
    left = candles().iloc[[0]].copy()
    left.loc[0, "symbol"] = None
    left.loc[0, "date"] = pd.NaT
    result = reconcile_market_data(
        left,
        candles().iloc[[0]],
        left_snapshot_id="left",
        right_snapshot_id="right",
    )
    assert result["summary"]["left_invalid_key_rows"] == 1

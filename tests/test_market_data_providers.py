import pandas as pd
import pytest

from aurum.market_data.providers import MEGAArchiveProvider, mega_symbol_from_source


def test_mega_symbol_resolution_supports_all_archive_layouts():
    assert mega_symbol_from_source("M1/DJ30_M1_2013.csv.gz") == "DJ30"
    assert mega_symbol_from_source("M1/EURUSD_M1_2003.csv.gz") == "EURUSD"
    assert mega_symbol_from_source("M1/USDINDEX_M1_2017.csv.gz") == "USDINDEX"
    assert mega_symbol_from_source("M1/WTI_M1_2011.csv.gz") == "WTI"
    assert mega_symbol_from_source("M1/XAUUSD_M1_2003.csv.gz") == "XAUUSD"
    assert mega_symbol_from_source("BTCUSD_M1/2012.csv.gz") == "BTCUSD"


def test_mega_provider_discovers_six_markets_and_loads_one_partition(tmp_path):
    raw = tmp_path / "raw"
    (raw / "M1").mkdir(parents=True)
    (raw / "BTCUSD_M1").mkdir()
    symbols = ["DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD"]
    for symbol in symbols:
        pd.DataFrame({"date": ["2026-01-01T00:00:00Z"], "close": [100.0]}).to_csv(
            raw / "M1" / f"{symbol}_M1_2026.csv.gz", index=False, compression="gzip"
        )
    pd.DataFrame({"date": ["2026-01-01T00:00:00Z"], "close": [50000.0]}).to_csv(
        raw / "BTCUSD_M1" / "2026.csv.gz", index=False, compression="gzip"
    )

    provider = MEGAArchiveProvider(raw)
    inventory = provider.discover_sources()
    assert set(inventory) == {"DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"}
    frame = provider.load_market("BTCUSD")
    assert frame["symbol"].unique().tolist() == ["BTCUSD"]
    assert frame["source_provider"].unique().tolist() == ["mega_archive"]
    assert frame["source_file"].unique().tolist() == ["BTCUSD_M1/2026.csv.gz"]
    assert "available_at" not in frame.columns


def test_mega_provider_fails_closed_for_unknown_and_missing_files(tmp_path):
    raw = tmp_path / "raw"
    (raw / "M1").mkdir(parents=True)
    (raw / "M1" / "UNKNOWN_M1_2026.csv").touch()
    provider = MEGAArchiveProvider(raw)
    with pytest.raises(ValueError, match="Unrecognized"):
        provider.discover_sources()


def test_mega_provider_rejects_unsupported_market(tmp_path):
    provider = MEGAArchiveProvider(tmp_path)
    with pytest.raises(ValueError, match="Unsupported"):
        provider.load_market("ETHUSD")

from datetime import UTC, datetime, timedelta

import pytest

from aurum.reference.instruments import (
    CanonicalInstrument,
    InstrumentMaster,
    ProviderInstrumentMapping,
)


def instrument(key: str = "FX.EURUSD.SPOT") -> CanonicalInstrument:
    return CanonicalInstrument(
        instrument_id=key,
        display_symbol="EURUSD",
        asset_class="forex",
        instrument_type="spot_fx",
        base_currency="EUR",
        quote_currency="USD",
    )


def mapping(
    mapping_id: str,
    instrument_id: str,
    start: datetime,
    end: datetime | None = None,
) -> ProviderInstrumentMapping:
    return ProviderInstrumentMapping(
        mapping_id=mapping_id,
        provider_id="mega",
        source_symbol="EURUSD",
        instrument_id=instrument_id,
        valid_from=start,
        valid_to=end,
        evidence_ref="operator-reviewed-source-manifest",
    )


def test_master_resolves_provider_symbol_as_of_effective_time(tmp_path):
    master = InstrumentMaster(tmp_path / "master.sqlite")
    master.register_instrument(instrument())
    start = datetime(2020, 1, 1, tzinfo=UTC)
    master.add_mapping(mapping("map-1", "FX.EURUSD.SPOT", start))
    resolved = master.resolve("MEGA", "EURUSD", datetime(2024, 1, 1, tzinfo=UTC))
    assert resolved.instrument_id == "FX.EURUSD.SPOT"


def test_master_rejects_unknown_instrument_and_overlapping_mapping(tmp_path):
    master = InstrumentMaster(tmp_path / "master.sqlite")
    start = datetime(2020, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="unknown canonical"):
        master.add_mapping(mapping("map-1", "FX.EURUSD.SPOT", start))
    master.register_instrument(instrument())
    master.add_mapping(mapping("map-1", "FX.EURUSD.SPOT", start))
    with pytest.raises(ValueError, match="overlaps"):
        master.add_mapping(mapping("map-2", "FX.EURUSD.SPOT", start + timedelta(days=1)))


def test_master_allows_non_overlapping_symbol_reassignment(tmp_path):
    master = InstrumentMaster(tmp_path / "master.sqlite")
    master.register_instrument(instrument())
    master.register_instrument(instrument("FX.EURUSD.CFD"))
    pivot = datetime(2024, 1, 1, tzinfo=UTC)
    master.add_mapping(
        mapping("old", "FX.EURUSD.SPOT", datetime(2020, 1, 1, tzinfo=UTC), pivot)
    )
    master.add_mapping(mapping("new", "FX.EURUSD.CFD", pivot))
    previous = master.resolve("mega", "EURUSD", pivot - timedelta(seconds=1))
    assert previous.instrument_id == "FX.EURUSD.SPOT"
    assert master.resolve("mega", "EURUSD", pivot).instrument_id == "FX.EURUSD.CFD"


def test_master_requires_timezone_aware_validity_and_rejects_drift(tmp_path):
    master = InstrumentMaster(tmp_path / "master.sqlite")
    with pytest.raises(ValueError, match="timezone-aware"):
        master.add_mapping(mapping("bad", "FX.EURUSD.SPOT", datetime(2020, 1, 1)))
    master.register_instrument(instrument())
    drifted = CanonicalInstrument(
        instrument_id="FX.EURUSD.SPOT",
        display_symbol="EURUSD",
        asset_class="forex",
        instrument_type="cfd",
    )
    with pytest.raises(ValueError, match="different metadata"):
        master.register_instrument(drifted)

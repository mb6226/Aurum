"""Provider-neutral raw market-data source contracts and local MEGA archive adapter."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pandas as pd

SUPPORTED_SUFFIXES = (".csv", ".csv.gz", ".parquet", ".pq")
DEFAULT_MARKETS = frozenset({"DJ30", "EURUSD", "USDINDEX", "WTI", "XAUUSD", "BTCUSD"})


@dataclass(frozen=True)
class MarketSourceFile:
    provider_id: str
    source_symbol: str
    path: Path


class RawMarketDataProvider(Protocol):
    """Contract for read-only raw market-data providers."""

    provider_id: str

    def discover_sources(self) -> dict[str, list[MarketSourceFile]]: ...

    def load_market(self, symbol: str) -> pd.DataFrame: ...


def mega_symbol_from_source(source_file: str | Path) -> str:
    """Resolve the known MEGA archive folder/filename layouts to source symbols."""
    parts = Path(source_file).parts
    normalized_parts = [part.upper() for part in parts]
    if "BTCUSD_M1" in normalized_parts:
        return "BTCUSD"
    filename = Path(parts[-1]).name.upper() if parts else ""
    match = re.match(r"(DJ30|EURUSD|USDINDEX|WTI|XAUUSD)_M1_", filename)
    if match:
        return match.group(1)
    match = re.match(r"([A-Z0-9]+)_", filename)
    if match and match.group(1) in DEFAULT_MARKETS:
        return match.group(1)
    return "UNKNOWN"


class MEGAArchiveProvider:
    """Read downloaded MEGA archive files one market at a time.

    This adapter reads local files only; it does not connect to MEGA or assert
    vendor publication/availability semantics.
    """

    provider_id = "mega_archive"

    def __init__(
        self,
        root: str | Path,
        expected_markets: frozenset[str] = DEFAULT_MARKETS,
    ) -> None:
        self.root = Path(root)
        self.expected_markets = frozenset(symbol.upper() for symbol in expected_markets)

    def discover_sources(self) -> dict[str, list[MarketSourceFile]]:
        sources = {symbol: [] for symbol in sorted(self.expected_markets)}
        unknown: list[str] = []
        if not self.root.exists():
            raise FileNotFoundError(f"Raw market-data directory not found: {self.root}")
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or not path.name.lower().endswith(SUPPORTED_SUFFIXES):
                continue
            relative = path.relative_to(self.root)
            symbol = mega_symbol_from_source(relative)
            if symbol not in self.expected_markets:
                unknown.append(str(relative))
                continue
            sources[symbol].append(
                MarketSourceFile(
                    provider_id=self.provider_id,
                    source_symbol=symbol,
                    path=path,
                )
            )
        if unknown:
            raise ValueError("Unrecognized market source files: " + ", ".join(unknown))
        missing = [symbol for symbol, files in sources.items() if not files]
        if missing:
            raise ValueError("Missing expected market source files: " + ", ".join(missing))
        return sources

    def load_market(self, symbol: str) -> pd.DataFrame:
        normalized = symbol.upper()
        if normalized not in self.expected_markets:
            raise ValueError(f"Unsupported market symbol: {symbol}")
        inventory = self.discover_sources()
        frames: list[pd.DataFrame] = []
        for source in inventory[normalized]:
            path = source.path
            if path.name.lower().endswith((".csv", ".csv.gz")):
                frame = pd.read_csv(path, compression="infer")
            else:
                frame = pd.read_parquet(path)
            frame["source_file"] = str(path.relative_to(self.root))
            frame["symbol"] = source.source_symbol
            frame["source_symbol"] = source.source_symbol
            frame["source_provider"] = source.provider_id
            frames.append(frame)
        if not frames:
            raise FileNotFoundError(f"No source files found for {normalized}")
        return pd.concat(frames, ignore_index=True, sort=False)

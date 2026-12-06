"""Configuration loading (TOML → validated models)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from apms.domain.models import (
    CASH_INSTRUMENT_ID,
    BandConfig,
    Instrument,
    PolicySettings,
)

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


class ConfigError(ValueError):
    pass


def _read(path: Path) -> dict[str, Any]:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def load_universe(path: Path) -> tuple[Instrument, ...]:
    raw = _read(path).get("instrument", [])
    instruments = tuple(Instrument(**item) for item in raw)
    ids = [i.id for i in instruments]
    if len(ids) != len(set(ids)):
        raise ConfigError("duplicate instrument ids in universe")
    if CASH_INSTRUMENT_ID not in ids:
        raise ConfigError(f"universe must contain {CASH_INSTRUMENT_ID}")
    return instruments


def load_bands(path: Path) -> tuple[dict[int, BandConfig], PolicySettings]:
    raw = _read(path)
    bands = {int(k): BandConfig(band=int(k), **v) for k, v in raw["band"].items()}
    if set(bands) != {1, 2, 3, 4, 5}:
        raise ConfigError("risk bands 1..5 must all be defined")
    return bands, PolicySettings(**raw["policy"])


def load_market(path: Path) -> dict[str, Any]:
    return _read(path)


@dataclass(frozen=True)
class AppConfig:
    universe: tuple[Instrument, ...]
    bands: dict[int, BandConfig]
    policy: PolicySettings
    market: dict[str, Any]
    agents: dict[str, Any]

    @property
    def instrument_ids(self) -> tuple[str, ...]:
        return tuple(i.id for i in self.universe)


def load_config(config_dir: Path | str = DEFAULT_CONFIG_DIR) -> AppConfig:
    d = Path(config_dir)
    bands, policy = load_bands(d / "risk_bands.toml")
    return AppConfig(
        universe=load_universe(d / "universe.toml"),
        bands=bands,
        policy=policy,
        market=load_market(d / "market.toml"),
        agents=_read(d / "agents.toml"),
    )

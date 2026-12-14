"""Configuration loading and validation (config/settings.toml)."""

import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "config" / "settings.toml"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    raw: dict
    root: Path

    def path(self, key: str) -> Path:
        return self.root / self.raw["paths"][key]

    @property
    def splits(self) -> dict:
        return {k: (datetime.fromisoformat(a), datetime.fromisoformat(b)) for k, (a, b) in self.raw["splits"].items()}

    def __getitem__(self, section):
        return self.raw[section]


def load(path: Path = DEFAULT, root: Path = ROOT) -> Settings:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    validate(raw)
    return Settings(raw, root)


def validate(raw: dict) -> None:
    for section in ("safety", "project", "paths", "data", "splits", "costs", "account", "resources"):
        if section not in raw:
            raise ConfigError(f"missing [{section}]")
    s = raw["safety"]
    if s.get("LIVE_TRADING") is not False or s.get("allow_broker_orders") is not False:
        raise ConfigError("LIVE_TRADING and allow_broker_orders must be false - this is a research-only project")
    spans = []
    for name, span in raw["splits"].items():
        if len(span) != 2:
            raise ConfigError(f"split {name} needs [start, end]")
        a, b = (datetime.fromisoformat(x) for x in span)
        if a >= b:
            raise ConfigError(f"split {name}: start must be before end")
        spans.append((a, b, name))
    spans.sort()
    for (a1, b1, n1), (a2, b2, n2) in zip(spans, spans[1:]):
        if a2 < b1:
            raise ConfigError(f"splits {n1} and {n2} overlap (data leakage)")
    bad = set(raw["data"]["timeframes"]) - {"M1", "M5", "M15", "H1", "H4", "D1"}
    if bad:
        raise ConfigError(f"unsupported timeframes {sorted(bad)}")
    if raw["data"]["broker_clock"] not in ("EET_EU_DST", "UTC"):
        raise ConfigError("broker_clock must be EET_EU_DST or UTC")
    for k in ("spread_floor", "slippage_entry", "slippage_stop", "commission_per_lot"):
        if raw["costs"][k] < 0:
            raise ConfigError(f"costs.{k} must be >= 0")
    if raw["resources"]["max_parallel_jobs"] < 1:
        raise ConfigError("resources.max_parallel_jobs must be >= 1")

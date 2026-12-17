"""Loads, validates and versions industry configuration. No industry logic lives here."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import yaml

OPS = {"eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "missing", "present"}
CATEGORIES = {"infrastructure", "labour"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    industry: str
    version: str
    effective_from: datetime
    fingerprint: str      # hash of the content, stamped on every result for audit
    body: dict


def parse_config(text: str) -> Config:
    try:
        b = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"Not valid YAML: {e}") from e
    if not isinstance(b, dict):
        raise ConfigError("Config must be a YAML mapping")
    for key in ("industry", "version", "effective_from", "transaction_types",
                "outcomes", "default_outcome", "cost_drivers", "outcome_values"):
        if key not in b:
            raise ConfigError(f"Missing required section: {key}")
    names = [o["name"] for o in b["outcomes"]] + [b["default_outcome"]]
    for o in b["outcomes"]:
        if not o.get("when"):
            raise ConfigError(f"Outcome '{o['name']}' has no conditions")
        for c in o["when"]:
            if c.get("op") not in OPS or "field" not in c:
                raise ConfigError(f"Bad condition in outcome '{o['name']}': {c}")
            if c["op"] not in ("missing", "present") and not ({"value", "other_field"} & set(c)):
                raise ConfigError(f"Condition needs value or other_field: {c}")
    defaults = b["outcome_values"].get("default", {})
    for n in names:
        if n not in defaults:
            raise ConfigError(f"No default value or penalty set for outcome '{n}'")
    for section in (b["cost_drivers"], b.get("shared_costs") or {}):
        for name, d in section.items():
            if d.get("category") not in CATEGORIES:
                raise ConfigError(f"Cost '{name}' needs category infrastructure or labour")
    for name, d in b["cost_drivers"].items():
        if "usage_field" not in d or float(d.get("rate", -1)) < 0:
            raise ConfigError(f"Cost driver '{name}' needs usage_field and a rate of 0 or more")
    for t in b["outcome_values"].get("by_transaction_type") or {}:
        if t not in b["transaction_types"]:
            raise ConfigError(f"Values given for unknown transaction type '{t}'")
    return Config(b["industry"], str(b["version"]),
                  datetime.fromisoformat(str(b["effective_from"])),
                  hashlib.sha256(text.encode()).hexdigest()[:10], b)


class Registry:
    """All versions of all configs. A transaction uses the version in force at its timestamp."""

    def __init__(self, configs=()):
        self._c: dict[str, list[Config]] = {}
        for c in configs:
            self.add(c)

    def add(self, cfg: Config, replace=False):
        versions = self._c.setdefault(cfg.industry, [])
        if any(v.version == cfg.version for v in versions):
            if not replace:
                raise ConfigError(f"{cfg.industry} v{cfg.version} already exists. Versions are immutable.")
            versions[:] = [v for v in versions if v.version != cfg.version]
        versions.append(cfg)
        versions.sort(key=lambda v: v.effective_from)

    def copy(self):
        return Registry(c for vs in self._c.values() for c in vs)

    def industries(self):
        return sorted(self._c)

    def versions(self, industry):
        return list(self._c.get(industry, []))

    def at(self, industry, when: datetime):
        live = [c for c in self._c.get(industry, []) if c.effective_from <= when]
        return live[-1] if live else None


def load_registry(folder) -> Registry:
    return Registry(parse_config(p.read_text(encoding="utf-8"))
                    for p in sorted(Path(folder).glob("*.yaml")))

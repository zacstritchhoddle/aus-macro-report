"""Reads the source registry, config/sources.toml."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import PROJECT_ROOT

REGISTRY_PATH = PROJECT_ROOT / "config" / "sources.toml"


@dataclass(frozen=True)
class Source:
    id: str
    publisher: str
    title: str
    kind: str
    url: str
    update_signal: str
    extra: dict = field(default_factory=dict)

    def get(self, key: str, default=None):
        return self.extra.get(key, default)


def load(path: Path = REGISTRY_PATH) -> dict[str, Source]:
    raw = tomllib.loads(path.read_text())
    out = {}
    for sid, d in raw["sources"].items():
        core = {k: d[k] for k in ("publisher", "title", "kind", "url", "update_signal")}
        extra = {k: v for k, v in d.items() if k not in core}
        out[sid] = Source(id=sid, extra=extra, **core)
    return out


def calendar(path: Path = REGISTRY_PATH) -> list[dict]:
    return sorted(tomllib.loads(path.read_text()).get("calendar", []), key=lambda e: e["date"])

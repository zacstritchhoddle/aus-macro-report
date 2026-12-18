"""Reads the source registry, config/sources.toml."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import PROJECT_ROOT
from .sources import abs_api

REGISTRY_PATH = PROJECT_ROOT / "config" / "sources.toml"


@dataclass(frozen=True)
class Source:
    id: str
    publisher: str
    title: str
    kind: str
    url: str
    extra: dict = field(default_factory=dict)

    def get(self, key: str, default=None):
        return self.extra.get(key, default)


def load(path: Path = REGISTRY_PATH) -> dict[str, Source]:
    raw = tomllib.loads(path.read_text())
    out = {}
    for sid, d in raw["sources"].items():
        d = dict(d)
        if d["kind"] == "abs_data":
            d.setdefault("url", abs_api.query_url(d["dataflow"], d["key"], d.get("start")))
        core = {k: d.pop(k) for k in ("publisher", "title", "kind", "url")}
        out[sid] = Source(id=sid, extra=d, **core)
    return out

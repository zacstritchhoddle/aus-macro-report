"""ABS release pages. The page is archived unchanged, and the figures the report uses are
archived beside it as a facts file of key=value lines, each read from that page."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Callable

from .. import archive
from ..registry import Source
from . import http


def fetch_page(source: Source, get: Callable[..., bytes] = http.get,
               now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)) -> Path:
    stamp = now().strftime("%Y-%m-%dT%H:%M:%SZ")
    return archive.store(source.id, "page.html", get(source.url, accept="text/html"), url=source.url,
                         retrieved_at=stamp, vintage=source.get("release_date"), method="http")


def store_facts(source: Source, text: str, retrieved_at: str, method: str) -> Path:
    return archive.store(source.id, "facts.txt", text.encode(), url=source.url, retrieved_at=retrieved_at,
                         vintage=source.get("release_date"), method=method)


def parse_facts(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def number(value: str) -> float:
    """Turns '−43,500', '+0.1' or '4.9%' into a float."""
    clean = value.replace(",", "").replace("%", "").replace("−", "-").replace("+", "").strip()
    return float(clean)


def date(value: str) -> dt.date:
    """Turns an ABS style d/mm/yyyy date into a date."""
    d, m, y = (int(x) for x in value.split("/"))
    return dt.date(y, m, d)

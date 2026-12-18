"""RBA fetchers: cash rate table, Board statements and RSS feeds."""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from .. import archive
from ..registry import Source
from . import http

_ROW = re.compile(r"<tr[^>]*>\s*<t[hd][^>]*>\s*(\d{1,2} \w{3} \d{4})\s*</t[hd]>\s*<td[^>]*>\s*([-+−]?[\d.]+)\s*</td>\s*<td[^>]*>\s*([\d.]+)\s*</td>", re.S)


def fetch(source: Source, filename: str, get: Callable[..., bytes] = http.get,
          now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)) -> Path:
    stamp = now().strftime("%Y-%m-%dT%H:%M:%SZ")
    return archive.store(source.id, filename, get(source.url), url=source.url, retrieved_at=stamp,
                         vintage=source.get("release_date"), method="http")


def parse_cash_rate_html(html: str) -> list[tuple[str, float, float]]:
    """Rows of (effective date ISO, change in points, target %) from the cash rate page table."""
    rows = []
    for d, chg, tgt in _ROW.findall(html):
        iso = dt.datetime.strptime(d, "%d %b %Y").date().isoformat()
        rows.append((iso, float(chg.replace("−", "-")), float(tgt)))
    return sorted(rows)


def parse_cash_rate_csv(text: str) -> list[tuple[str, float, float]]:
    rows = [(r["effective_date"], float(r["change_percentage_points"]), float(r["cash_rate_target_percent"]))
            for r in csv.DictReader(io.StringIO(text))]
    return sorted(rows)


def parse_rss(data: bytes) -> list[dict[str, str]]:
    root = ET.fromstring(data)
    items = []
    for item in root.iter("item"):
        items.append({t: (item.findtext(t) or "").strip() for t in ("title", "link", "pubDate")})
    return items


def parse_statement(text: str) -> dict[str, str]:
    """Paragraphs stored as 'P1: text' lines."""
    out = {}
    for line in text.splitlines():
        if ": " in line:
            k, v = line.split(": ", 1)
            out[k] = v
    return out

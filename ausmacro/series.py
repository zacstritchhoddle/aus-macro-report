"""Reads archived files into clean values. Pure apart from reading the archive."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from . import archive
from .sources import abs_api, abs_release, rba


@dataclass(frozen=True)
class Provenance:
    source_id: str
    url: str
    retrieved_at: str
    vintage: str | None
    method: str
    sha256: str


def _prov(meta: dict) -> Provenance:
    return Provenance(meta["source_id"], meta["url"], meta["retrieved_at"], meta["vintage"], meta["method"], meta["sha256"])


def sdmx(source_id: str, by: str | None = None) -> tuple[dict[str, dict[str, float]], Provenance]:
    """Observations grouped by one dimension (or one group named 'all'), each a {period: value} dict in period order."""
    path, meta = archive.latest(source_id)
    raw = path.read_bytes()
    rows = abs_api.parse_generic_xml(raw) if path.suffix == ".xml" else list(csv.DictReader(io.StringIO(raw.decode())))
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        group = r[by] if by else "all"
        out.setdefault(group, {})[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])
    return {g: dict(sorted(v.items())) for g, v in out.items()}, _prov(meta)


def facts(source_id: str) -> tuple[dict[str, str], Provenance]:
    path, meta = archive.latest(source_id, "facts.txt")
    return abs_release.parse_facts(path.read_text()), _prov(meta)


def cash_rate() -> tuple[list[tuple[str, float, float]], Provenance]:
    path, meta = archive.latest("rba_cash_rate")
    text = path.read_text()
    rows = rba.parse_cash_rate_csv(text) if path.suffix == ".csv" else rba.parse_cash_rate_html(text)
    return rows, _prov(meta)


def statement() -> tuple[dict[str, str], Provenance]:
    path, meta = archive.latest("rba_statement", "statement.txt")
    return rba.parse_statement(path.read_text()), _prov(meta)


def csv_series(source_id: str, filename: str = "series.csv") -> tuple[dict[str, float], Provenance]:
    """A plain period,value file, in period order."""
    path, meta = archive.latest(source_id, filename)
    rows = csv.DictReader(io.StringIO(path.read_text()))
    return dict(sorted((r["period"], float(r["value"])) for r in rows)), _prov(meta)


def text(source_id: str, filename: str) -> tuple[str, Provenance]:
    path, meta = archive.latest(source_id, filename)
    return path.read_text(), _prov(meta)

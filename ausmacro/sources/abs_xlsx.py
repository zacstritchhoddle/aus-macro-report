"""Reads one series from an ABS time series workbook (the xlsx files published with each release), using only the
standard library. Each Data sheet holds one series per column, with its Series ID in the tenth row and dates as
Excel serial numbers in column A."""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
import xml.etree.ElementTree as ET

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_EPOCH = dt.date(1899, 12, 30)


def _rows(z: zipfile.ZipFile, target: str, shared: list[str]) -> list[dict[str, str]]:
    rows = []
    for r in ET.fromstring(z.read(target)).iter(f"{{{_NS['m']}}}row"):
        row = {}
        for c in r.findall("m:c", _NS):
            v = c.find("m:v", _NS)
            if v is None:
                continue
            col = re.match(r"[A-Z]+", c.get("r")).group()
            row[col] = shared[int(v.text)] if c.get("t") == "s" else v.text
        rows.append(row)
    return rows


def _period(serial: str, frequency: str) -> str:
    d = _EPOCH + dt.timedelta(days=int(float(serial)))
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}" if frequency == "Quarter" else f"{d.year}-{d.month:02d}"


def series(data: bytes, series_id: str) -> dict[str, float]:
    """The values of the series with this Series ID, keyed by period (2026-Q3 or 2026-10)."""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS)]
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    for sheet in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", _NS):
        if not sheet.get("name", "").startswith("Data"):
            continue
        rows = _rows(z, "xl/" + rels[sheet.get(_REL)].lstrip("/").removeprefix("xl/"), shared)
        meta = {r.get("A"): r for r in rows[1:10]}
        for col, sid in meta.get("Series ID", {}).items():
            if sid == series_id:
                frequency = meta["Frequency"][col]
                return {_period(r["A"], frequency): float(r[col]) for r in rows[10:] if r.get("A") and col in r}
    raise KeyError(f"series {series_id} not in workbook")

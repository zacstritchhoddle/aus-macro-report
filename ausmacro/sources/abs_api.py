"""ABS Data API (SDMX REST): query addresses and the SDMX-CSV response format."""
from __future__ import annotations

import csv
import io

BASE = "https://data.api.abs.gov.au/rest/data"
ACCEPT = "application/vnd.sdmx.data+csv;labels=both;version=1.0.0"


def query_url(dataflow: str, key: str, start: str | None = None) -> str:
    url = f"{BASE}/ABS,{dataflow}/{key}"
    return url + (f"?startPeriod={start}" if start else "")


def parse_csv(data: bytes) -> tuple[list[dict[str, str]], dict[str, dict[str, str]]]:
    """Observations and the ABS's own labels for every code in them.

    With labels=both the ABS writes each header as "MEASURE: Measure" and each coded value as "M13: Unemployment
    rate". Rows keep the codes. Labels are returned separately as {column: {code: label}}.
    """
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")))
    header = [h.split(": ", 1)[0] for h in next(reader, [])]
    rows, labels = [], {}
    for values in reader:
        row = {}
        for col, value in zip(header, values):
            code, sep, label = value.partition(": ")
            if sep and col not in ("TIME_PERIOD", "OBS_VALUE"):
                labels.setdefault(col, {})[code] = label
                value = code
            row[col] = value
        if row.get("OBS_VALUE", "") != "":
            rows.append(row)
    return rows, labels


def dimensions(row: dict[str, str]) -> list[str]:
    """The dimension columns of an SDMX-CSV row, in the order of a data key's positions.

    SDMX-CSV writes DATAFLOW first, then one column per dimension in the data structure's order, then TIME_PERIOD,
    OBS_VALUE and the attributes, so the dimensions are the columns between DATAFLOW and TIME_PERIOD."""
    cols = list(row)
    if "TIME_PERIOD" not in cols:
        raise ValueError("no TIME_PERIOD column in the response")
    return [c for c in cols[: cols.index("TIME_PERIOD")] if c != "DATAFLOW"]


def series(rows: list[dict[str, str]], **where: str) -> dict[str, float]:
    """Observations whose dimensions match every value given, as {period: value} in period order.

    Values stay in the unit the ABS publishes them in, which UNIT_MEASURE and UNIT_MULT describe.
    Raises KeyError when nothing matches, so a missing series stops the build instead of going blank.
    """
    out = {}
    for r in rows:
        if all(r.get(k) == v for k, v in where.items()):
            if r["TIME_PERIOD"] in out:
                raise ValueError(f"more than one observation for {where} in {r['TIME_PERIOD']}")
            out[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])
    if not out:
        raise KeyError(f"no observations for {where}")
    return dict(sorted(out.items()))


def unit(rows: list[dict[str, str]], **where: str) -> tuple[str, int]:
    """UNIT_MEASURE and UNIT_MULT (a power of ten) of the matching observations."""
    for r in rows:
        if all(r.get(k) == v for k, v in where.items()):
            return r.get("UNIT_MEASURE", ""), int(r.get("UNIT_MULT") or 0)
    raise KeyError(f"no observations for {where}")

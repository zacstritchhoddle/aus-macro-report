"""ABS Data API (SDMX REST): query addresses and the SDMX-CSV response format."""
from __future__ import annotations

import csv
import io

BASE = "https://data.api.abs.gov.au/rest/data"
ACCEPT = "application/vnd.sdmx.data+csv;version=1.0.0"
NON_DIMENSIONS = {"DATAFLOW", "TIME_PERIOD", "OBS_VALUE", "UNIT_MEASURE", "UNIT_MULT", "OBS_STATUS",
                  "OBS_COMMENT", "DECIMALS", "BASE_PERIOD"}


def query_url(dataflow: str, key: str, start: str | None = None) -> str:
    url = f"{BASE}/ABS,{dataflow}/{key}"
    return url + (f"?startPeriod={start}" if start else "")


def parse_csv(data: bytes) -> list[dict[str, str]]:
    """One dict per observation, with every column of the response."""
    text = data.decode("utf-8-sig")
    return [row for row in csv.DictReader(io.StringIO(text)) if row.get("OBS_VALUE", "") != ""]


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

"""Bank for International Settlements data API, CSV responses (https://stats.bis.org/api/v1/data/...)."""
from __future__ import annotations

import csv
import io


def parse(data: bytes) -> dict:
    """{title, observations {period: value}} for a response holding one series."""
    rows = [r for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))) if r.get("OBS_VALUE", "") not in ("", "NaN")]
    if not rows:
        raise ValueError("no observations in the response")
    titles = {r.get("TITLE", "").strip() for r in rows}
    if len(titles) > 1:
        raise ValueError("more than one series in the response")
    mult = int(rows[0].get("UNIT_MULT") or 0)
    obs = {r["TIME_PERIOD"]: float(r["OBS_VALUE"]) * 10 ** mult for r in rows}
    return {"title": titles.pop(), "observations": dict(sorted(obs.items()))}

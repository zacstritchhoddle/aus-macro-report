"""ABS Data API (SDMX 2.1) fetcher and parser."""
from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from .. import archive
from ..registry import Source
from . import http

SDMX_GENERIC = "application/vnd.sdmx.genericdata+xml;version=2.1"
NS = {"generic": "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic"}


def query_url(source: Source, updated_after: str | None = None) -> str:
    url = source.url + ("&" if "?" in source.url else "?") + "dimensionAtObservation=AllDimensions"
    if updated_after:
        url += "&updatedAfter=" + updated_after.replace(":", "%3A").replace("+", "%2B")
    return url


def fetch(source: Source, vintage: str | None = None, get: Callable[..., bytes] = http.get,
          now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)) -> Path:
    data = get(query_url(source), accept=SDMX_GENERIC)
    stamp = now().strftime("%Y-%m-%dT%H:%M:%SZ")
    return archive.store(source.id, "response.xml", data, url=query_url(source), retrieved_at=stamp,
                         vintage=vintage, method="http")


def parse_generic_xml(data: bytes) -> list[dict[str, str]]:
    """Each observation as a dict of its dimension values plus TIME_PERIOD and OBS_VALUE."""
    root = ET.fromstring(data)
    rows = []
    for obs in root.iter(f"{{{NS['generic']}}}Obs"):
        row = {v.get("id"): v.get("value") for v in obs.find("generic:ObsKey", NS)}
        row["OBS_VALUE"] = obs.find("generic:ObsValue", NS).get("value")
        rows.append(row)
    return rows

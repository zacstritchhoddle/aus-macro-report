"""Checks each source's parsed content against the shape it should have, before anything is saved.

A source that fails a check is treated like one that could not be read: its last good data is kept and the run is
marked failed, so a change in a publisher's format stops the update instead of publishing wrong numbers.

For time series the checks are:
- every observation has a period of the series' frequency and a finite value
- each series keeps one unit throughout
- against the last saved version, no series has disappeared, no series' latest period has moved backwards and no
  series has changed its unit. Revised values are expected and allowed.
"""
from __future__ import annotations

import math
import re

PERIOD = {"M": r"\d{4}-(0[1-9]|1[0-2])", "Q": r"\d{4}-Q[1-4]", "A": r"\d{4}"}
DAY = r"\d{4}-\d{2}-\d{2}"
NOT_DIMENSIONS = {"TIME_PERIOD", "OBS_VALUE", "UNIT_MEASURE", "UNIT_MULT"}


class SchemaError(ValueError):
    """The content does not have the shape the report relies on."""


def check(kind: str, src_options: dict, new: object, old: object | None) -> None:
    """Raises SchemaError when new content from a source of this kind is malformed or has drifted from old."""
    if kind == "abs_data":
        _series_checks(_abs_series(src_options, new), _abs_series(src_options, old) if old else None)
    elif kind == "rba_table":
        _series_checks(_rba_series(new), _rba_series(old) if old else None)
    elif kind == "abs_table":
        _series_checks(_abs_table_series(new), _abs_table_series(old) if old else None)


def _finite(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _abs_series(options: dict, content: object) -> dict[tuple, tuple[str, dict[str, object]]]:
    """{series identity: (unit, {period: value})} from an ABS Data API result."""
    if not isinstance(content, dict) or not content.get("rows"):
        raise SchemaError("no observations")
    rows = content["rows"]
    present = {v for r in rows for k, v in r.items() if k not in NOT_DIMENSIONS}
    for part in (options.get("key") or "").split("."):
        missing = [c for c in part.split("+") if c and c not in present]
        if missing:
            raise SchemaError(f"requested codes missing from the response: {', '.join(missing)}")
    out: dict[tuple, tuple[str, dict[str, object]]] = {}
    for r in rows:
        ident = tuple(sorted((k, v) for k, v in r.items() if k not in NOT_DIMENSIONS))
        pattern = PERIOD.get(r.get("FREQ", ""))
        if pattern is None or not re.fullmatch(pattern, r.get("TIME_PERIOD", "")):
            raise SchemaError(f"period {r.get('TIME_PERIOD')!r} does not fit frequency {r.get('FREQ')!r}")
        if not _finite(r.get("OBS_VALUE")):
            raise SchemaError(f"value {r.get('OBS_VALUE')!r} in {r['TIME_PERIOD']} is not a number")
        unit = f"{r.get('UNIT_MEASURE', '')} x10^{r.get('UNIT_MULT') or 0}"
        held_unit, values = out.setdefault(ident, (unit, {}))
        if unit != held_unit:
            raise SchemaError(f"series {_name(ident)} mixes units {held_unit} and {unit}")
        if r["TIME_PERIOD"] in values:
            raise SchemaError(f"series {_name(ident)} has two values for {r['TIME_PERIOD']}")
        values[r["TIME_PERIOD"]] = r["OBS_VALUE"]
    return out


def _rba_series(content: object) -> dict[tuple, tuple[str, dict[str, object]]]:
    if not isinstance(content, dict) or not content:
        raise SchemaError("no series")
    out = {}
    for sid, s in content.items():
        obs = s.get("observations") or {}
        if not obs:
            raise SchemaError(f"{sid} has no observations")
        if not s.get("units") or not s.get("frequency"):
            raise SchemaError(f"{sid} has no units or frequency")
        bad = [d for d, v in obs.items() if not re.fullmatch(DAY, d) or not _finite(v)]
        if bad:
            raise SchemaError(f"{sid} has malformed observations at {bad[:3]}")
        out[(sid,)] = (f"{s['units']}, {s['frequency']}", obs)
    return out


def _abs_table_series(content: object) -> dict[tuple, tuple[str, dict[str, object]]]:
    values = content.get("values") if isinstance(content, dict) else None
    if not values:
        raise SchemaError("no observations")
    bad = [p for p, v in values.items() if not re.fullmatch(PERIOD["Q"], p) or not _finite(v)]
    if bad:
        raise SchemaError(f"malformed observations at {bad[:3]}")
    return {(content.get("series_id"),): ("", values)}


def _name(ident: tuple) -> object:
    return dict(ident) if ident and isinstance(ident[0], tuple) else ident[0]


def _series_checks(new: dict[tuple, tuple[str, dict]], old: dict[tuple, tuple[str, dict]] | None) -> None:
    if not old:
        return
    for ident, (unit, values) in old.items():
        if ident not in new:
            raise SchemaError(f"series {_name(ident)} is no longer published")
        new_unit, new_values = new[ident]
        if new_unit != unit:
            raise SchemaError(f"series {_name(ident)} changed unit from {unit} to {new_unit}")
        if max(new_values) < max(values):
            raise SchemaError(f"series {_name(ident)} now ends at {max(new_values)}, before {max(values)}")

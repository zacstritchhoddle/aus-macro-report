"""Checks each source's parsed content against the shape it should have, before anything is saved.

A source that fails a check is treated like one that could not be read: its last good data is kept and the run is
marked failed, so a change in a publisher's format stops the update instead of publishing wrong numbers.

For time series the checks are:
- every observation has a period of the series' frequency and a finite value
- each series keeps one unit throughout
- against the last saved version, no series has disappeared, no series' latest period has moved backwards and no
  series has changed its unit. Revised values are expected and allowed. Only series that the source's current query
  (an ABS key, an RBA table's series list, a workbook's series ID) still asks for are compared, so editing the query
  in config/sources.toml never freezes a source: saved content is never held to codes it was not read with.
- each code asked for in an ABS Data API key is present in the dimension of its position in the key
- an ABS series is identified by its dimension codes alone, so a new attribute column in a response is not read as
  a new series

Every other kind of source is checked for the fields the report reads, and against the last saved version for
going backwards: a release page's reference period, the decisions table's length and latest decision, the dates of
the policy statement, the commodity prices release and the forecast documents, and the forecast rows' labels.
A glossary must hold every entry config/terms.toml takes from it, and an explainer must carry its own title (the
one saved before, or one close to the title in the registry), so a renamed heading or a page that is not the
expected document (a "page not found" page, an index page) keeps the last good copy instead of being saved.
A kind of source with no check is refused, so nothing is saved unchecked.
"""
from __future__ import annotations

import math
import re

PERIOD = {"M": r"\d{4}-(0[1-9]|1[0-2])", "Q": r"\d{4}-Q[1-4]", "A": r"\d{4}"}
DAY = r"\d{4}-\d{2}-\d{2}"
NOT_DIMENSIONS = {"TIME_PERIOD", "OBS_VALUE", "UNIT_MEASURE", "UNIT_MULT"}

# The options that make up a source's query, by kind: what was asked for, as opposed to how it is read.
QUERY = {"abs_data": ("dataflow", "key"), "rba_table": ("series", "series_match"), "abs_table": ("file", "series_id")}


def query(kind: str, options: dict) -> dict | None:
    """The query options of a source of this kind, or None for a kind with no query."""
    fields = QUERY.get(kind)
    return None if fields is None else {k: options[k] for k in fields if k in options}


class SchemaError(ValueError):
    """The content does not have the shape the report relies on."""


def check(kind: str, src_options: dict, new: object, old: object | None, *,
          dimensions: list[str] | None = None, saved_options: dict | None = None, source: object = None) -> None:
    """Raises SchemaError when new content from a source of this kind is malformed or has drifted from old.

    kind is the name of the fetch handler that read the source (its kind, or for RBA pages its source id).
    dimensions, for ABS Data API sources, are the response's dimension columns in key order.
    saved_options, when known, are the query options old was read with (see QUERY); src_options are the current ones.
    source is the registry entry, for the checks that need its id or title (glossaries and explainers)."""
    checker = CHECKS.get(kind)
    if checker is None:
        raise SchemaError(f"no shape check for sources of kind {kind!r}")
    checker(src_options, new, old, {"dimensions": dimensions, "saved": saved_options, "source": source})


def _finite(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _requested_codes(key: str, rows: list[dict], dimensions: list[str] | None) -> None:
    """Every code asked for in the key is present in its own dimension. Without the dimension order (a check of
    saved content), every code is looked for in any dimension."""
    parts = key.split(".") if key else []
    if dimensions is not None and parts:
        if len(parts) != len(dimensions):
            raise SchemaError(f"the key has {len(parts)} parts but the response has {len(dimensions)} dimensions "
                              f"({', '.join(dimensions)})")
        for dim, part in zip(dimensions, parts):
            present = {r.get(dim) for r in rows}
            missing = [c for c in part.split("+") if c and c not in present]
            if missing:
                raise SchemaError(f"requested {dim} codes missing from the response: {', '.join(missing)}")
        return
    present = {v for r in rows for k, v in r.items() if k not in NOT_DIMENSIONS}
    for part in parts:
        missing = [c for c in part.split("+") if c and c not in present]
        if missing:
            raise SchemaError(f"requested codes missing from the response: {', '.join(missing)}")


def _abs_series(content: object, dimensions: list[str] | None = None
                ) -> dict[tuple, tuple[str, dict[str, object]]]:
    """{series identity: (unit, {period: value})} from an ABS Data API result. A series is identified by its codes in
    the dimension columns when they are known, otherwise by every column but the period, value and unit."""
    if not isinstance(content, dict) or not content.get("rows"):
        raise SchemaError("no observations")
    rows = content["rows"]
    out: dict[tuple, tuple[str, dict[str, object]]] = {}
    for r in rows:
        ident = (tuple(sorted((k, r.get(k)) for k in dimensions)) if dimensions else
                 tuple(sorted((k, v) for k, v in r.items() if k not in NOT_DIMENSIONS)))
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


def _unit_kind(unit: str) -> str:
    """A unit without the base period of an index. The RBA moves the Index of Commodity Prices to a new base year from
    time to time and restates the whole series on it, which is not a change of measure."""
    return re.sub(r"\d{4}(?:[/\u2013-]\d{2,4})?\s*=\s*100\b", "=100", unit)


def _series_checks(new: dict[tuple, tuple[str, dict]], old: dict[tuple, tuple[str, dict]] | None) -> None:
    if not old:
        return
    for ident, (unit, values) in old.items():
        if ident not in new:
            raise SchemaError(f"series {_name(ident)} is no longer published")
        new_unit, new_values = new[ident]
        if _unit_kind(new_unit) != _unit_kind(unit):
            raise SchemaError(f"series {_name(ident)} changed unit from {unit} to {new_unit}")
        if max(new_values) < max(values):
            raise SchemaError(f"series {_name(ident)} now ends at {max(new_values)}, before {max(values)}")


# Checks of the other kinds of source.

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def _need(cond: object, message: str) -> None:
    if not cond:
        raise SchemaError(message)


def _day(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(DAY, value) is not None


def _text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _texts(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all(_text(v) for v in value)


def _period_end(period: object) -> int | None:
    """The month a reference period ends in, counted from year 0, for 2026-10, 2026-Q3, 2025-26 or 2026."""
    p = str(period or "")
    if m := re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", p):
        return int(m[1]) * 12 + int(m[2])
    if m := re.fullmatch(r"(\d{4})-Q([1-4])", p):
        return int(m[1]) * 12 + int(m[2]) * 3
    if m := re.fullmatch(r"(\d{4})-(\d{2})", p):
        return (int(m[1]) + 1) * 12 + 6
    if m := re.fullmatch(r"\d{4}", p):
        return int(p) * 12 + 12
    return None


def _month_year(text: object) -> int | None:
    m = re.fullmatch(r"(%s) (\d{4})" % "|".join(MONTHS), str(text or "").strip())
    return int(m[2]) * 12 + MONTHS.index(m[1]) + 1 if m else None


def _not_older(new: object, old: object, what: str) -> None:
    """ISO days or YYYY-MM issues compare as text."""
    if old and new and str(new) < str(old):
        raise SchemaError(f"{what} {new} is older than the {what} {old} saved before")


def _check_abs_data(options, new, old, ctx) -> None:
    dimensions = ctx["dimensions"]
    new_series = _abs_series(new, dimensions)
    key = options.get("key") or ""
    _requested_codes(key, new["rows"], dimensions)
    saved = ctx["saved"]
    if not old:
        return
    if saved is not None and (saved.get("dataflow", options.get("dataflow")) != options.get("dataflow")
                              or len(str(saved.get("key", key)).split(".")) != len(key.split("."))):
        return  # another dataflow, or another structure of key: no saved series is the same series as a new one
    # Saved content is held only to what the current key still asks for, never to codes it was not read with.
    old_series = _abs_series(old, dimensions)
    parts = key.split(".") if key else []
    if dimensions and len(parts) == len(dimensions):
        wanted = {dim: set(part.split("+")) for dim, part in zip(dimensions, parts) if part}
        old_series = {i: v for i, v in old_series.items() if all(val in wanted[k] for k, val in i if k in wanted)}
    _series_checks(new_series, old_series)


def _check_rba_table(options, new, old, ctx) -> None:
    old_series = _rba_series(old) if old else None
    if old_series:
        # Only series the current query still asks for must still be published.
        if options.get("series_match"):
            old_series = {i: v for i, v in old_series.items() if re.fullmatch(options["series_match"], i[0])}
        elif options.get("series"):
            old_series = {i: v for i, v in old_series.items() if i[0] in options["series"]}
    _series_checks(_rba_series(new), old_series)


def _check_abs_table(options, new, old, ctx) -> None:
    # A saved series of another series ID (the registry's series_id was edited) is not the same series.
    same = isinstance(old, dict) and isinstance(new, dict) and old.get("series_id") == new.get("series_id")
    _series_checks(_abs_table_series(new), _abs_table_series(old) if same else None)


def _check_abs_release(options, new, old, ctx) -> None:
    _need(isinstance(new, dict), "the release page gave nothing")
    for field in ("title", "reference_period", "period", "frequency"):
        _need(_text(new.get(field)), f"the release page has no {field}")
    _need(_day(new.get("release_date")), f"release date {new.get('release_date')!r} is not a day")
    nxt = new.get("next_release_date")
    _need(nxt is None or _day(nxt), f"next release date {nxt!r} is not a day")
    end = _period_end(new["period"])
    _need(end is not None, f"period {new['period']!r} is not a month, quarter or year")
    _need(isinstance(new.get("key_statistics"), list) and isinstance(new.get("commentary"), list),
          "the release page has no key statistics or commentary list")
    if old:
        before = _period_end(old.get("period"))
        if before is not None and end < before:
            raise SchemaError(f"period {new['period']} is before the period {old['period']} saved before")


def _check_abs_lf_methodology(options, new, old, ctx) -> None:
    _need(isinstance(new, dict), "the methodology page gave nothing")
    moves = new.get("movements")
    _need(isinstance(moves, dict) and moves, "no movements in the confidence interval table")
    for name, m in moves.items():
        _need(isinstance(m, dict) and all(_finite(m.get(k)) for k in ("change", "lower", "upper")),
              f"movement {name} lacks a change or its interval")
    end = _month_year(new.get("to_period"))
    _need(end is not None, f"to_period {new.get('to_period')!r} is not a month")
    if old and (before := _month_year(old.get("to_period"))) is not None and end < before:
        raise SchemaError(f"to_period {new['to_period']} is before {old['to_period']} saved before")
    # A new edition may drop a row; the one the page reads must be there. A re-read of the same edition loses none.
    _need("employment" in moves, "the employment movement is not in the table")
    if old and old.get("to_period") == new.get("to_period"):
        lost = sorted(set(old.get("movements") or {}) - set(moves))
        _need(not lost, f"movements no longer in the table: {', '.join(lost)}")


def _check_rba_cash_rate(options, new, old, ctx) -> None:
    _need(isinstance(new, dict), "the cash rate page gave nothing")
    changes = new.get("changes")
    _need(isinstance(changes, list) and changes, "no rows in the cash rate decisions table")
    for row in changes:
        _need(isinstance(row, list) and len(row) == 3 and _day(row[0]) and _finite(row[1]) and _finite(row[2]),
              f"malformed decisions row {row!r}")
    dates = [row[0] for row in changes]
    _need(dates == sorted(dates) and len(set(dates)) == len(dates), "decision dates are not in order or repeat")
    latest = new.get("latest")
    _need(isinstance(latest, dict) and _day(latest.get("effective_date")) and _finite(latest.get("cash_rate_target")),
          "no latest decision")
    _need(_text(latest.get("media_release_url")), "the latest decision has no media release link")
    if old:
        old_changes = old.get("changes") or []
        if len(changes) < len(old_changes):
            raise SchemaError(f"the decisions table has {len(changes)} rows, fewer than the {len(old_changes)} "
                              "saved before")
        if old_changes:
            _not_older(dates[-1], old_changes[-1][0], "latest decision")
        _not_older(latest["effective_date"], (old.get("latest") or {}).get("effective_date"), "latest decision")


def _check_rba_statement(options, new, old, ctx) -> None:
    _need(isinstance(new, dict), "the statement page gave nothing")
    _need(_day(new.get("date")), f"statement date {new.get('date')!r} is not a day")
    _need(_texts(new.get("paragraphs")), "the statement has no paragraphs")
    _need(_text(new.get("url")), "the statement has no address")
    if old:
        _not_older(new["date"], old.get("date"), "statement date")


def _check_rba_smp(options, new, old, ctx) -> None:
    _forecast_rows(new, old, "values", "Statement on Monetary Policy", ("cpi",),
                   same=bool(old) and isinstance(new, dict) and old.get("issue") == new.get("issue"))
    _need(isinstance(new.get("issue"), str) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", new["issue"]),
          f"issue {new.get('issue')!r} is not a month")
    if old:
        _not_older(new["issue"], old.get("issue"), "issue")


def _check_treasury(options, new, old, ctx) -> None:
    _need(isinstance(new, dict), "the forecast document gave nothing")
    _need(_text(new.get("pdf_url")), "no document address")
    for field in ("release_date", "published"):
        value = new.get(field)
        _need(value is None or re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", str(value)), f"{field} {value!r} is not a date")
    same = bool(old) and (old.get("release_date") or old.get("published")) == \
        (new.get("release_date") or new.get("published"))
    _forecast_rows(new, old, "economic", "economic forecasts", ("cpi", "unemployment_rate"), same=same)
    _need(isinstance(new.get("aggregates"), list) and new["aggregates"], "no budget aggregates")
    # The newest document is chosen by its release date, but its outcome columns decide which years are forecasts.
    _need(isinstance(new.get("outcome_years"), list) and new["outcome_years"], "no outcome years read")
    for row in new["aggregates"]:
        _need(isinstance(row, list) and len(row) == 3 and _text(row[0]) and _finite(row[2]),
              f"malformed budget aggregates row {row!r}")
    if options.get("sentences"):
        _need(_texts(new.get("sentences")), "no sentences read from the document")
    if old:
        new_date = new.get("release_date") or new.get("published")
        old_date = old.get("release_date") or old.get("published")
        _not_older(new_date, old_date, "document date")
        if same:
            lost = sorted({r[0] for r in old.get("aggregates") or []} - {r[0] for r in new["aggregates"]})
            _need(not lost, f"budget aggregates no longer read: {', '.join(lost)}")


def _forecast_rows(new: object, old: object, field: str, what: str, needed: tuple[str, ...] = (),
                   same: bool = False) -> None:
    """Forecast tables: labels for every row, finite values, and the rows the page reads. A re-read of the same
    document must still read every row read before; a newer document may drop a row the page does not read, so that
    one changed table never stops the source updating for good."""
    _need(isinstance(new, dict), f"the {what} gave nothing")
    labels = new.get("labels")
    _need(isinstance(labels, dict) and labels and all(_text(v) for v in labels.values()), f"the {what} has no row labels")
    rows = new.get(field)
    _need(isinstance(rows, list) and rows, f"the {what} has no values")
    for row in rows:
        _need(isinstance(row, list) and len(row) == 3 and _text(row[0]) and _text(row[1]) and _finite(row[2]),
              f"malformed {what} row {row!r}")
        _need(row[0] in labels, f"the {what} row {row[0]!r} has no label")
    missing = [k for k in needed if k not in labels]
    _need(not missing, f"the {what} has no {', '.join(missing)} row")
    if old and same:
        lost = sorted(set(old.get("labels") or {}) - set(labels))
        _need(not lost, f"rows no longer read from the {what}: {', '.join(lost)}")


def _check_rba_icp_release(options, new, old, ctx) -> None:
    _need(isinstance(new, dict), "the commodity prices release gave nothing")
    _need(_day(new.get("date")), f"release date {new.get('date')!r} is not a day")
    _need(_texts(new.get("paragraphs")), "the release has no paragraphs")
    _need(_text(new.get("url")) and _text(new.get("title")), "the release has no title or address")
    if old:
        _not_older(new["date"], old.get("date"), "release date")


def _check_rba_board_schedule(options, new, old, ctx) -> None:
    _need(isinstance(new, list) and new, "no meetings in the Board's schedule")
    for m in new:
        _need(isinstance(m, dict) and all(_day(m.get(k)) for k in ("start_date", "end_date", "decision_date")),
              f"malformed meeting {m!r}")


def _check_glossary(options, new, old, ctx) -> None:
    entries = new.get("entries") if isinstance(new, dict) else None
    _need(isinstance(entries, dict) and entries, "no glossary entries")
    for key, e in entries.items():
        _need(isinstance(e, dict) and _text(e.get("term")) and _text(e.get("definition")),
              f"glossary entry {key!r} has no term or definition")
    source = ctx["source"]
    if source is not None:
        from . import glossary  # the terms the page defines, and the entry each takes from its glossary
        needed = sorted({t.entry for t in glossary.terms() if t.source == source.id})
        missing = [e for e in needed if e not in entries]
        _need(not missing, f"the glossary has no entry {', '.join(repr(e) for e in missing)}, which the page "
                           "quotes from it")


def _title_words(title: object) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", str(title or "").lower()) if len(w) >= 4 and not w.startswith("explainer")}


def _check_explainer(options, new, old, ctx) -> None:
    _need(isinstance(new, dict) and _text(new.get("title")), "the explainer has no title")
    _need(_texts(new.get("sentences")), "the explainer has no sentences")
    # The page must be the explainer itself: the title saved before, or, when it has changed or nothing was saved, a
    # title sharing at least half of the significant words of the title the registry gives it or of the title saved
    # before. A shorter retitle ('The Terms of Trade' for 'Australia and the Global Economy – The Terms of Trade Boom')
    # is accepted when every significant word of it is in one of those titles and it has two such words or keeps a
    # quarter of the sentences saved before; a page such as 'Page not found' or 'Explainers' never is.
    title = new["title"]
    saved = old.get("title") if isinstance(old, dict) else None
    if saved and " ".join(title.split()).lower() == " ".join(str(saved).split()).lower():
        return
    source = ctx["source"]
    known = [w for w in (_title_words(getattr(source, "title", None)), _title_words(saved)) if w]
    if not known:
        return
    words = _title_words(title)
    if any(2 * len(w & words) >= len(w) for w in known):
        return
    before = set(old.get("sentences") or []) if isinstance(old, dict) and isinstance(old.get("sentences"), list) \
        else set()
    kept = sum(1 for x in new["sentences"] if x in before)
    shorter = bool(words) and words <= set().union(*known) and (len(words) >= 2 or 4 * kept >= len(new["sentences"]))
    _need(shorter,
          f"the page's title {title!r} is not the explainer's" + (f" (saved before as {saved!r})" if saved else "")
          + (f"; the registry names it {source.title!r}" if source is not None else ""))


CHECKS = {
    "abs_data": _check_abs_data,
    "abs_release": _check_abs_release,
    "abs_lf_methodology": _check_abs_lf_methodology,
    "abs_table": _check_abs_table,
    "rba_table": _check_rba_table,
    "rba_cash_rate": _check_rba_cash_rate,
    "rba_statement": _check_rba_statement,
    "rba_smp": _check_rba_smp,
    "rba_board_schedule": _check_rba_board_schedule,
    "rba_icp_release": _check_rba_icp_release,
    "treasury_index": _check_treasury,
    "glossary": _check_glossary,
    "explainer": _check_explainer,
}

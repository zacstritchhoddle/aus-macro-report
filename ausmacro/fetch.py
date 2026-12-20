"""Fetches every source in the registry, parses it, and saves what changed.

For each source the parsed content is written to data/<source_id>.json, beside data/manifest.json, which records
each address read with the SHA-256 of its raw response, and the time the content last changed.
A source whose parsed content is unchanged is left as it is, so the data folder only changes when a publisher
releases something new. The repository's history is the record of every earlier version.

Before it is saved, the content of each data source is checked against the shape it is expected to have
(see validate.py). Content that fails the check is not saved: the source keeps its last good data and the run
is marked failed. With --raw, the raw responses of every source that changed are also kept, under
<dir>/<date>/<source_id>/, so each saved version can be traced to the bytes it was parsed from.

For every source it tries, the manifest also records when it was last tried ("checked_at"), when it was last read
and checked successfully ("last_ok_at") and why its last try failed ("last_error", null when it succeeded), so the
page can say which sources could not be confirmed. Each address is read once per run, and reads share one HTTP
session, which gives up on a host that keeps timing out and stops at the run's deadline (see sources/http.py).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin

from . import PROJECT_ROOT, registry, validate
from .registry import Source
from .sources import abs_api, abs_xlsx, forecasts, glossary, http, pages, rba_csv

DATA_ROOT = PROJECT_ROOT / "data"
Get = Callable[..., bytes]


class Fetched:
    """What one source returned: parsed content plus each address read and the SHA-256 of its raw response."""

    def __init__(self) -> None:
        self.reads: list[dict] = []
        self.raw: list[tuple[str, bytes]] = []
        self.dimensions: list[str] | None = None  # an ABS Data API response's dimension columns, in key order

    def get(self, get: Get, url: str, accept: str = "*/*") -> bytes:
        data = get(url, accept=accept)
        self.reads.append({"url": url, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
        self.raw.append((url, data))
        return data


def _text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader  # used only for Treasury documents, which are published as PDF

    reader = PdfReader(io.BytesIO(data))
    # One page-break convention: the parsers in sources/forecasts.py split the text on forecasts.PAGE_BREAK.
    return f"\n{forecasts.PAGE_BREAK}\n".join(page.extract_text() or "" for page in reader.pages)


def _abs_data(src: Source, get: Get, f: Fetched) -> object:
    url = abs_api.query_url(src.get("dataflow"), src.get("key"), src.get("start"))
    rows, labels = abs_api.parse_csv(f.get(get, url, abs_api.ACCEPT))
    if not rows:
        raise ValueError(f"no observations from {url}")
    f.dimensions = abs_api.dimensions(rows[0])
    drop = ("DATAFLOW", "OBS_STATUS", "OBS_COMMENT", "DECIMALS", "BASE_PERIOD")
    keep = [k for k in rows[0] if k not in drop]
    rows = sorted(({k: r[k] for k in keep} for r in rows), key=lambda r: [r[k] for k in keep if k != "OBS_VALUE"])
    return {"labels": {k: v for k, v in labels.items() if k in keep}, "rows": rows}


def _abs_release(src: Source, get: Get, f: Fetched) -> object:
    html = _text(f.get(get, src.url))
    release = pages.abs_release(html)
    method = re.search(r'href="([^"#]*/methodologies/[^"#]+)"', html)
    release["methodology_url"] = urljoin(src.url, method.group(1)) if method else None
    return release


def _abs_table(src: Source, get: Get, f: Fetched) -> object:
    """One series from a time series workbook linked from the release's latest-release page."""
    html = _text(f.get(get, src.url))
    link = re.search(r'href="([^"]*/' + re.escape(src.get("file")) + r')"', html)
    if not link:
        raise ValueError(f"no link to {src.get('file')} on the release page")
    url = urljoin(src.url, link.group(1))
    values = abs_xlsx.series(f.get(get, url), src.get("series_id"))
    start = src.get("start", "")
    return {"url": url, "series_id": src.get("series_id"), "values": {k: v for k, v in values.items() if k >= start}}


def _abs_lf_methodology(src: Source, get: Get, f: Fetched) -> object:
    # The release page links the methodology page for the same reference month.
    release = _text(f.get(get, registry.load()["abs_lf_release"].url))
    link = re.search(r'href="([^"#]*/methodologies/labour-force-australia-methodology/[^"#]+)"', release)
    url = urljoin(src.url, link.group(1)) if link else src.url
    out = pages.lf_sampling_error(_text(f.get(get, url)))
    out["url"] = url
    return out


def _rba_table(src: Source, get: Get, f: Fetched) -> object:
    table = rba_csv.parse(f.get(get, src.url))
    start = src.get("start", "")
    out = {}
    pattern = src.get("series_match")
    wanted = [sid for sid in table if re.fullmatch(pattern, sid)] if pattern else src.get("series", [])
    if not wanted:
        raise ValueError(f"no series matching {pattern} in the table")
    for sid in wanted:
        s = table[sid]  # KeyError: the RBA has renamed or dropped the series
        s["observations"] = {d: v for d, v in s["observations"].items() if d >= start}
        if not s["observations"]:
            raise ValueError(f"{sid} has no observations since {start}")
        out[sid] = s
    return out


def _rba_cash_rate(src: Source, get: Get, f: Fetched) -> object:
    html = _text(f.get(get, src.url))
    return {"changes": pages.cash_rate_changes(html), "latest": pages.latest_policy_decision(html, src.url)}


def _rba_statement(src: Source, get: Get, f: Fetched) -> object:
    decision = pages.latest_policy_decision(_text(f.get(get, src.url)), src.url)
    statement = pages.policy_statement(_text(f.get(get, decision["media_release_url"])))
    statement["url"] = statement.get("url") or decision["media_release_url"]
    return statement


def _rba_smp(src: Source, get: Get, f: Fetched) -> object:
    feed = src.get("feed")
    issue = forecasts.latest_smp_url(_text(f.get(get, feed)))
    if not re.search(r"/smp/\d{4}/[a-z]{3}/?$", issue):
        issue = _latest_smp_issue(_text(f.get(get, src.url)), src.url)
    url = urljoin(issue.rstrip("/") + "/", "outlook.html")
    smp = forecasts.smp_forecasts(_text(f.get(get, url)))
    # Rows in the order the table prints them, each row's periods in date order.
    order = {k: i for i, k in enumerate(smp.rows)}
    ordered = sorted(smp.values.items(), key=lambda kv: (order.get(kv[0][0], len(order)), kv[0][0], kv[0][1]))
    return {"url": url, "issue": smp.issue, "actual_periods": list(smp.actual_periods),
            "actual_cells": [list(c) for c in smp.actual_cells], "labels": smp.labels,
            "values": [[k[0], k[1], v] for k, v in ordered],
            "subtitle": smp.subtitle, "notes": list(smp.notes), "rows": list(smp.rows), "sections": smp.sections,
            "as_printed": [[k[0], k[1], smp.as_printed[k]] for k, _ in ordered if k in smp.as_printed]}


def _latest_smp_issue(index_html: str, base: str) -> str:
    """The newest issue linked from the Statement on Monetary Policy index page."""
    months = {m: i for i, m in enumerate(("feb", "may", "aug", "nov"))}
    found = {(int(y), months[m]): f"/publications/smp/{y}/{m}/"
             for y, m in re.findall(r'href="[^"]*/publications/smp/(\d{4})/(feb|may|aug|nov)/"', index_html)}
    if not found:
        raise ValueError("no Statement on Monetary Policy issue linked from the index page")
    return urljoin(base, found[max(found)])


def _rba_icp_release(src: Source, get: Get, f: Fetched) -> object:
    """The newest monthly release linked from the Index of Commodity Prices page, or from its newest year page."""
    index = _text(f.get(get, src.url))
    url = pages.latest_icp_url(index, src.url)
    for year in ([] if url else pages.icp_year_urls(index, src.url)):
        url = pages.latest_icp_url(_text(f.get(get, year)), year)
        if url:
            break
    if not url:
        raise ValueError("no Index of Commodity Prices release linked from the index page")
    release = pages.icp_release(_text(f.get(get, url)))
    release["url"] = url
    return release


def _rba_board_schedule(src: Source, get: Get, f: Fetched) -> object:
    return pages.board_meetings(_text(f.get(get, src.url)))


def _treasury(src: Source, get: Get, f: Fetched) -> object:
    index = _text(f.get(get, src.url))
    links = forecasts.treasury_pdf_links(index, src.url)
    pdf_url = links.get(src.get("document")) or links.get("full")
    if pdf_url is None:
        raise ValueError(f"no {src.get('document')} PDF on {src.url}: found {sorted(links)}")
    text = _pdf_text(f.get(get, pdf_url))
    fc = forecasts.treasury_forecasts(text, TREASURY_DOCUMENTS.get(src.get("document")))
    # The index page may not state a release date (the Budget's does not). The day printed on the document's cover is
    # then the release date. A document with neither fails, so an undated document is never ranked or shown.
    released = forecasts.treasury_document_date(index, fc)
    return {"pdf_url": pdf_url, "release_date": released, "published": fc.published,
            "outcome_years": list(fc.outcome_years), "labels": fc.labels, "document": fc.document,
            "economic": [[k[0], k[1], v] for k, v in sorted(fc.economic.items())],
            "aggregates": [[k[0], k[1], v] for k, v in sorted(fc.aggregates.items())],
            "rows": list(fc.rows), "notes": fc.notes,
            "as_printed": [[k[0], k[1], t] for k, t in sorted(fc.as_printed.items())],
            "sentences": forecasts.treasury_sentences(text) if src.get("sentences") else []}


# The registry names each Treasury document by its file; the parser checks the document names itself the same way.
TREASURY_DOCUMENTS = {"part_1": "myefo", "bp1": "budget"}


def _methodology_url(src: Source, get: Get, f: Fetched) -> str:
    """The dated methodology page that the matching release page links to."""
    release = _text(f.get(get, registry.load()[src.get("release")].url))
    base = src.url.rsplit("/", 1)[0]
    path = base.split("abs.gov.au", 1)[1]
    link = re.search(r'href="([^"#]*%s/[^"#/]+)"' % re.escape(path), release)
    if not link:
        raise ValueError(f"no methodology link on the {src.get('release')} page")
    return urljoin(src.url, link.group(1))


def _edition_url(src: Source, get: Get, f: Fetched) -> str:
    """A page of the newest edition of a publication that is issued by year, such as .../2025/glossary."""
    index = _text(f.get(get, src.url))
    path = src.url.split("abs.gov.au", 1)[1]
    years = {int(y) for y in re.findall(r'href="[^"]*%s/(\d{4})[/"]' % re.escape(path), index)}
    if not years:
        raise ValueError(f"no editions linked from {src.url}")
    return f"{src.url}/{max(years)}/{src.get('page')}"


def _explainer(src: Source, get: Get, f: Fetched) -> object:
    return pages.explainer(_text(f.get(get, src.url)))


def _glossary(src: Source, get: Get, f: Fetched) -> object:
    if src.get("release"):
        url = _methodology_url(src, get, f)
    elif src.get("page"):
        url = _edition_url(src, get, f)
    else:
        url = src.url
    page = _text(f.get(get, url))
    if src.get("format") == "rba":
        entries = glossary.rba(page)
    else:
        entries = glossary.abs_headings(page, src.get("section", "Glossary"))
    if not entries:
        raise ValueError(f"no glossary entries on {url}")
    return {"url": url, "entries": entries}


HANDLERS: dict[str, Callable[[Source, Get, Fetched], object]] = {
    "abs_data": _abs_data,
    "abs_release": _abs_release,
    "abs_lf_methodology": _abs_lf_methodology,
    "abs_table": _abs_table,
    "rba_table": _rba_table,
    "rba_cash_rate": _rba_cash_rate,
    "rba_statement": _rba_statement,
    "rba_smp": _rba_smp,
    "rba_board_schedule": _rba_board_schedule,
    "rba_icp_release": _rba_icp_release,
    "treasury_index": _treasury,
    "glossary": _glossary,
    "explainer": _explainer,
}


def handler_for(src: Source) -> Callable[[Source, Get, Fetched], object] | None:
    return HANDLERS.get(src.id) or HANDLERS.get(src.kind)


def canonical(content: object) -> str:
    return json.dumps(content, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def _once(get: Get) -> Get:
    """Wrap get so an address read by more than one source is requested once per run, and every source that reads
    it sees the same response (or the same failure), not responses from different editions."""
    seen: dict[tuple[str, str], bytes | Exception] = {}

    def cached(url: str, accept: str = "*/*"):
        key = (url, accept)
        if key not in seen:
            try:
                seen[key] = get(url, accept=accept)
            except Exception as exc:
                seen[key] = exc
        if isinstance(seen[key], Exception):
            raise seen[key]
        return seen[key]
    return cached


CHECK_TIMES = ("checked_at", "last_ok_at")
MAX_ERROR_CHARS = 300


def short_error(exc: BaseException) -> str:
    """A one-line reason for a failed read, safe to publish: no query strings or credentials in addresses."""
    text = f"{type(exc).__name__}: {exc}"
    text = re.sub(r"(\w+://)[^/\s@]+@", r"\1", text)                 # user:password@host
    text = re.sub(r"(\w+://[^\s?#'\"<>]+)[?#][^\s'\"<>]*", r"\1", text)  # ?query and #fragment
    text = re.sub(r"\b(gh[opsur]_|github_pat_)[A-Za-z0-9_]+", "[removed]", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= MAX_ERROR_CHARS else text[: MAX_ERROR_CHARS - 1].rstrip() + "…"


def only_check_times_differ(before: dict, after: dict) -> bool:
    """True when two manifests differ at most in when sources were checked, so there is nothing new to publish."""
    def strip(m: dict) -> dict:
        return {sid: {k: v for k, v in e.items() if k not in CHECK_TIMES} if isinstance(e, dict) else e
                for sid, e in m.items()}
    return strip(before) == strip(after)


def save_raw(raw_root: Path, day: str, source_id: str, raw: list[tuple[str, bytes]]) -> None:
    """Write each raw response as <raw_root>/<day>/<source_id>/<n>-<file name in the address>."""
    folder = raw_root / day / source_id
    folder.mkdir(parents=True, exist_ok=True)
    for n, (url, data) in enumerate(raw, 1):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", url.split("?")[0].rstrip("/").rsplit("/", 1)[-1])[:80] or "response"
        (folder / f"{n}-{name}").write_bytes(data)


def handler_name(src: Source) -> str | None:
    """The name a source's handler is registered under, which is also the name of its shape check."""
    return src.id if src.id in HANDLERS else src.kind if src.kind in HANDLERS else None


def run(only: list[str] | None = None, root: Path = DATA_ROOT, get: Get | None = None,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
        raw_root: Path | None = None, deadline_seconds: float | None = None) -> dict:
    """Fetch, check, parse and save. Returns {"changed": [...], "unchanged": [...], "failed": {source_id: error}}.

    Without get, reads go through one http.Session that stops reading at deadline_seconds after the start."""
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    result = {"changed": [], "unchanged": [], "failed": {}}
    get = _once(get or http.Session(deadline_seconds=deadline_seconds).get)
    for src in registry.load().values():
        handler = handler_for(src)
        if handler is None or (only and src.id not in only):
            continue
        f = Fetched()
        path = root / f"{src.id}.json"
        moment = now()
        stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
        entry = manifest.setdefault(src.id, {})
        entry.update(publisher=src.publisher, title=src.title, checked_at=stamp)
        entry.setdefault("last_ok_at", entry.get("retrieved_at"))  # content saved then was read successfully
        try:
            content = handler(src, get, f)
            content = json.loads(canonical(content))  # checked in the form it is saved in
            old = json.loads(path.read_text()) if path.exists() else None
            validate.check(handler_name(src) or src.kind, src.extra, content, old, dimensions=f.dimensions)
        except Exception as exc:  # a failed source keeps its last good data; the run reports it
            entry["last_error"] = result["failed"][src.id] = short_error(exc)
            continue
        entry.update(last_ok_at=stamp, last_error=None)
        text = canonical(content)
        digest = hashlib.sha256(text.encode()).hexdigest()
        if path.exists() and entry.get("content_sha256") == digest:
            result["unchanged"].append(src.id)
            continue
        path.write_text(text)
        if raw_root is not None:
            save_raw(raw_root, moment.strftime("%Y-%m-%d"), src.id, f.raw)
        entry.update(reads=f.reads, retrieved_at=stamp, content_sha256=digest)
        result["changed"].append(src.id)
    manifest_path.write_text(json.dumps(dict(sorted(manifest.items())), indent=1, ensure_ascii=False) + "\n")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch every registry source and save what changed.")
    ap.add_argument("sources", nargs="*", help="source ids to fetch (default: all)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any source fails")
    ap.add_argument("--raw", type=Path, help="also keep the raw responses of every source that changed in this folder")
    ap.add_argument("--deadline-minutes", type=float,
                    help="stop reading once this many minutes have passed; sources not read by then keep their data")
    ap.add_argument("--only-check-times-changed", type=Path, metavar="OLD_MANIFEST",
                    help="fetch nothing; exit 0 if data/manifest.json differs from OLD_MANIFEST only in check times, "
                         "1 otherwise")
    args = ap.parse_args(argv)
    if args.only_check_times_changed:
        before = json.loads(args.only_check_times_changed.read_text() or "{}")
        path = DATA_ROOT / "manifest.json"
        after = json.loads(path.read_text()) if path.exists() else {}
        return 0 if only_check_times_differ(before, after) else 1
    deadline = args.deadline_minutes * 60 if args.deadline_minutes else None
    result = run(args.sources or None, raw_root=args.raw, deadline_seconds=deadline)
    print(f"changed: {', '.join(result['changed']) or 'none'}")
    print(f"unchanged: {len(result['unchanged'])}")
    for sid, err in result["failed"].items():
        print(f"failed: {sid}: {err}", file=sys.stderr)
        if os.environ.get("GITHUB_ACTIONS"):  # shown on the workflow run's summary page
            print(f"::error title=Source not read: {sid}::{err.replace('%', '%25').replace(chr(10), '%0A')}")
    return 1 if args.strict and result["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())

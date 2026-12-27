"""Fetches every source in the registry, parses it, and saves what changed.

For each source the parsed content is written to data/<source_id>.json, beside data/manifest.json, which records
each address read with the SHA-256 of its raw response, the time the content last changed, and the query (an ABS
key, an RBA table's series, a workbook's series ID) the saved content was read with.
A source whose parsed content is unchanged is left as it is, so the data folder only changes when a publisher
releases something new. The repository's history is the record of every earlier version.

Before it is saved, the content of each data source is checked against the shape it is expected to have
(see validate.py). Content that fails the check is not saved: the source keeps its last good data and the run
is marked failed. With --raw, the raw responses of every source that changed are also kept, under
<dir>/<date>/<source_id>/, so each saved version can be traced to the bytes it was parsed from; the responses of a
source that failed are kept under <dir>/<date>/<source_id>/failed/, so a refused format change can be examined.

With --check-page, new content must also let the page build and the test suite pass. When it does not, the sources
whose new content breaks them are found, by trying the new content in smaller and smaller groups, and held back:
each keeps its last good data and is recorded as failed, like a source that failed its shape check, so the page says
so and every other source is still published. A true release that a test does not expect therefore never stops the
rest of the page updating.

For every source it tries, the manifest also records when it was last tried ("checked_at"), when it was last read
and checked successfully ("last_ok_at") and why its last try failed ("last_error", null when it succeeded), so the
page can say which sources could not be confirmed. Each address is read once per run, and reads share one HTTP
session, which gives up on a host that keeps timing out and stops at the run's deadline (see sources/http.py).
The manifest is written after every source, together with that source's data file and with interrupt signals held
off between the two writes, so a run that is stopped part way never leaves new data beside an old manifest.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime as dt
import functools
import hashlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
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
    # The dimension codes, the period, the value and its unit: attribute columns such as OBS_STATUS or a comment
    # are not kept, so an attribute the ABS adds to a dataflow changes neither the content nor a series' identity.
    keep = [k for k in rows[0] if k in f.dimensions or k in validate.NOT_DIMENSIONS]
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
    # The feed names the newest issue; when it cannot be read or parsed, or its newest item is not an issue, the
    # index page's links are read instead.
    try:
        issue = forecasts.latest_smp_url(_text(f.get(get, src.get("feed"))))
    except http.Skipped:  # the index page is on the same host, and would be skipped too
        raise
    except Exception:
        issue = ""
    if not re.search(r"/smp/\d{4}/[a-z]{3}/?$", issue or ""):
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


OUTAGE_DAYS = 14  # long enough for the ABS's announced closure from 23 December 2026 to 4 January 2027


def is_outage(exc: BaseException, last_ok_at: str | None, moment: dt.datetime) -> bool:
    """True when the publisher's own server says it is temporarily unavailable (HTTP 503) and the source was last read
    within OUTAGE_DAYS. Nothing here can fix that, so it need not fail every run; a longer one may be a retired
    address, and any other error may be a fault here, so those still do."""
    if not (isinstance(exc, urllib.error.HTTPError) and exc.code == 503 and last_ok_at):
        return False
    return moment - dt.datetime.fromisoformat(last_ok_at) <= dt.timedelta(days=OUTAGE_DAYS)


def only_check_times_differ(before: dict, after: dict) -> bool:
    """True when two manifests differ at most in when sources were checked, so there is nothing new to publish."""
    def strip(m: dict) -> dict:
        return {sid: {k: v for k, v in e.items() if k not in CHECK_TIMES} if isinstance(e, dict) else e
                for sid, e in m.items()}
    return strip(before) == strip(after)


def save_raw(raw_root: Path, day: str, source_id: str, raw: list[tuple[str, bytes]], failed: bool = False) -> None:
    """Write each raw response as <raw_root>/<day>/<source_id>/<n>-<file name in the address>, or under failed/ in
    that folder for a source whose content was refused."""
    folder = raw_root / day / source_id / ("failed" if failed else "")
    folder.mkdir(parents=True, exist_ok=True)
    for n, (url, data) in enumerate(raw, 1):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", url.split("?")[0].rstrip("/").rsplit("/", 1)[-1])[:80] or "response"
        (folder / f"{n}-{name}").write_bytes(data)


def handler_name(src: Source) -> str | None:
    """The name a source's handler is registered under, which is also the name of its shape check."""
    return src.id if src.id in HANDLERS else src.kind if src.kind in HANDLERS else None


def saved_query(src: Source, entry: dict) -> dict | None:
    """The query options the saved content of a source was read with: as the manifest records them, or for a
    manifest written before it recorded them, an ABS Data API key as read from the address the content came from.
    None when not known."""
    if isinstance(entry.get("query"), dict):
        return entry["query"]
    reads = entry.get("reads") or []
    if src.kind == "abs_data" and reads:
        m = re.search(r"/data/ABS,([^/]+)/([^/?]+)", reads[0].get("url", ""))
        if m:
            return {"dataflow": m[1], "key": m[2]}
    return None


def check_saved(src: Source, content: object, entry: dict) -> None:
    """The shape check of a source's saved content, with the query it was read with rather than the current one, which
    may have been edited since (a run that edits a key and then fails to read the source keeps the old content)."""
    options = {**src.extra, **(saved_query(src, entry) or {})}
    validate.check(handler_name(src) or src.kind, options, content, None, source=src)


# The RBA starts a new daily exchange rate file every few years (2018-2022, then 2023 to current), so the file at the
# same address then holds only the days since it began. No other source is known to restart.
RESTARTING = {"rba_exchange_rates"}
MAX_RESTART_GAP = dt.timedelta(days=10)  # longer than the Christmas and New Year break in daily observations


def with_saved_history(src: Source, content: object, old: object) -> object:
    """The content of a table that its publisher restarts, with the saved observations from before the new file
    begins put ahead of it. Every other source's content is returned as it is."""
    if src.id not in RESTARTING or not old:
        return content
    return {sid: _continued(s, old.get(sid) or {}, src.get("start", "")) for sid, s in content.items()}


def _continued(series: dict, saved: dict, start: str) -> dict:
    """The series with its saved history, or as it is when the two do not clearly join: another unit, or a gap too
    long to be a break in trading. The shape check then refuses it for the history it lacks."""
    first = min(series["observations"])
    earlier = {d: v for d, v in (saved.get("observations") or {}).items() if start <= d < first}
    if not earlier or saved.get("units") != series.get("units"):
        return series
    if dt.date.fromisoformat(first) - dt.date.fromisoformat(max(earlier)) > MAX_RESTART_GAP:
        return series
    return {**series, "observations": {**earlier, **series["observations"]}}


def superseded_by_budget(src: Source, root: Path) -> bool:
    """True for the MYEFO when the saved Budget was released after the saved MYEFO. Treasury's site is replaced at each
    Budget, so from then until the next MYEFO in December it may hold none, and the saved one is still the latest."""
    if src.id != "treasury_myefo":
        return False
    released = []
    for sid in ("treasury_myefo", "treasury_budget"):
        path = root / f"{sid}.json"
        released.append(json.loads(path.read_text()).get("release_date") if path.exists() else None)
    return all(released) and released[1] > released[0]


class HeldBack(Exception):
    """New content that passed its shape check but with which the page could not be built or a test failed."""


# A check of the data as saved: None when the page builds and the tests pass, otherwise the reason they do not.
Gate = Callable[[], "str | None"]
GATE_SECONDS = 120  # time allowed after the read deadline to find which new content breaks the page or the tests


def check_page_and_tests(timeout: float = 240, until: float | None = None,
                         clock: Callable[[], float] = time.monotonic) -> str | None:
    """Builds the page and runs the test suite on the data as saved, each in its own process, as the update job
    does before publishing. Returns None when both pass, otherwise a one-line reason. Each process is given at most
    timeout seconds, and none past until (a time on clock), so the check never runs past the time the run allows it."""
    def allowed() -> float:
        return timeout if until is None else min(timeout, until - clock())

    try:
        left = allowed()
        if left <= 0:
            return "the run had no time left to build the page and run the tests"
        build = subprocess.run([sys.executable, "-c", "from ausmacro import report; report.build()"],
                               cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=left)
        if build.returncode:
            lines = [l for l in build.stderr.strip().splitlines() if l.strip()]
            return "the page could not be built: " + (lines[-1].strip() if lines else f"exit {build.returncode}")
        left = allowed()
        if left <= 0:
            return "the run had no time left to run the tests"
        tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-rfE", "-p", "no:cacheprovider"],
                               cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=left)
    except subprocess.TimeoutExpired as exc:
        return f"the page build or the tests took longer than {exc.timeout:.0f} s"
    if tests.returncode:
        failed = [l for l in tests.stdout.splitlines() if re.match(r"^(SUB)?(FAILED|ERROR)[\[( ]", l)]
        return "a test failed: " + (failed[0] if failed else f"pytest exit {tests.returncode}")
    return None


@contextlib.contextmanager
def _uninterrupted():
    """Holds off SIGINT and SIGTERM (a cancelled or timed-out job step) until the block ends, so a data file and the
    manifest that describes it are written together."""
    held = (signal.SIGINT, signal.SIGTERM)
    try:
        before = signal.pthread_sigmask(signal.SIG_BLOCK, held)
    except (AttributeError, ValueError, OSError):  # no signal masks here, or not the main thread
        yield
        return
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


SAVED_FIELDS = ("reads", "retrieved_at", "content_sha256", "query", "last_ok_at", "last_error")


def run(only: list[str] | None = None, root: Path = DATA_ROOT, get: Get | None = None,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
        raw_root: Path | None = None, deadline_seconds: float | None = None, gate: Gate | None = None,
        gate_seconds: float | None = None, clock: Callable[[], float] = time.monotonic,
        started: float | None = None) -> dict:
    """Fetch, check, parse and save. Returns {"changed": [...], "unchanged": [...], "failed": {source_id: error},
    "outages": [...]}, where outages are the failed sources whose publisher is temporarily unavailable (is_outage).

    Without get, reads go through one http.Session that stops reading at deadline_seconds after the start.
    With gate, changed content is kept only if gate passes with it (see Gate); gate_seconds after the start, sources
    not yet checked by it are held back rather than published unchecked. started is when the run's time began on
    clock (default: now), so a gate cut off at the same time agrees with the run on when the time is up."""
    started = clock() if started is None else started
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    result = {"changed": [], "unchanged": [], "failed": {}, "outages": []}
    get = _once(get or http.Session(deadline_seconds=deadline_seconds).get)
    changed: list[dict] = []  # what each changed source had before, to put back if it is held back

    def write_manifest() -> None:
        manifest_path.write_text(json.dumps(dict(sorted(manifest.items())), indent=1, ensure_ascii=False) + "\n")

    def put(rec: dict, new: bool) -> None:
        """Writes a changed source's new or previous content and manifest fields, together."""
        text, fields = (rec["text"], rec["after"]) if new else (rec["before_text"], rec["before"])
        with _uninterrupted():
            if text is None:
                rec["path"].unlink(missing_ok=True)
            else:
                rec["path"].write_text(text)
            entry = manifest[rec["id"]]
            for k in SAVED_FIELDS:
                if k in fields:
                    entry[k] = fields[k]
                else:
                    entry.pop(k, None)
            write_manifest()

    def keep_unchanged(entry: dict, source_id: str, stamp: str) -> None:
        """Records a successful read that found nothing newer than the saved content."""
        entry.update(last_ok_at=stamp, last_error=None)
        with _uninterrupted():
            write_manifest()
        result["unchanged"].append(source_id)

    try:
        for src in registry.load().values():
            handler = handler_for(src)
            if handler is None or (only and src.id not in only):
                continue
            f = Fetched()
            path = root / f"{src.id}.json"
            moment = now()
            stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
            day = moment.strftime("%Y-%m-%d")
            entry = manifest.setdefault(src.id, {})
            entry.update(publisher=src.publisher, title=src.title, checked_at=stamp)
            entry.setdefault("last_ok_at", entry.get("retrieved_at"))  # content saved then was read successfully
            kind = handler_name(src) or src.kind
            try:
                content = handler(src, get, f)
                content = json.loads(canonical(content))  # checked in the form it is saved in
                old = json.loads(path.read_text()) if path.exists() else None
                content = with_saved_history(src, content, old)
                validate.check(kind, src.extra, content, old, dimensions=f.dimensions,
                               saved_options=saved_query(src, entry), source=src)
            except Exception as exc:  # a failed source keeps its last good data; the run reports it
                if isinstance(exc, forecasts.NotPublished) and superseded_by_budget(src, root):
                    keep_unchanged(entry, src.id, stamp)
                    continue
                entry["last_error"] = result["failed"][src.id] = short_error(exc)
                if is_outage(exc, entry["last_ok_at"], moment):
                    result["outages"].append(src.id)
                if raw_root is not None and f.raw:
                    save_raw(raw_root, day, src.id, f.raw, failed=True)
                with _uninterrupted():
                    write_manifest()
                continue
            text = canonical(content)
            digest = hashlib.sha256(text.encode()).hexdigest()
            query = validate.query(kind, src.extra)
            if path.exists() and entry.get("content_sha256") == digest:
                if query is not None:
                    entry["query"] = query  # the content is the same under the query as it now stands
                keep_unchanged(entry, src.id, stamp)
                continue
            rec = {"id": src.id, "path": path, "text": text, "raw": f.raw, "day": day,
                   "before_text": path.read_text() if path.exists() else None,
                   "before": {k: copy.deepcopy(entry[k]) for k in SAVED_FIELDS if k in entry}}
            rec["after"] = {**rec["before"], "reads": f.reads, "retrieved_at": stamp, "content_sha256": digest,
                            "last_ok_at": stamp, "last_error": None}
            if query is not None:
                rec["after"]["query"] = query
            put(rec, new=True)
            changed.append(rec)
            result["changed"].append(src.id)
        if gate is not None and changed:
            _hold_back_what_breaks(changed, gate, put, manifest, result, write_manifest,
                                   lambda: gate_seconds is not None and clock() - started >= gate_seconds)
        if raw_root is not None:
            for rec in changed:
                save_raw(raw_root, rec["day"], rec["id"], rec["raw"], failed=rec["id"] in result["failed"])
    finally:
        with _uninterrupted():
            write_manifest()
    return result


def _hold_back_what_breaks(changed: list[dict], gate: Gate, put, manifest: dict, result: dict, write_manifest,
                           out_of_time: Callable[[], bool]) -> None:
    """Keeps each changed source's new content only if the gate passes with it. The new content of every changed
    source is tried together first; if the gate fails, it is all taken out, and when the gate then passes, it is put
    back a group at a time in the order read: a group the gate passes with is kept, one it fails with is split in
    two and each half tried again, down to the single sources that are held back. What is kept therefore always
    passed the gate together. When the gate fails even without any new content, the fault is not in the new data,
    so all of it is kept and the failure is left for the update job's own test step to report. Whenever the time
    allowed has run out before a check could settle what to keep, the new content not yet passed is held back: it is
    never published unchecked, and the run never goes on past its time."""
    no_time = "the run had no time left to check that the page builds and the tests pass"

    def hold_back(rec: dict, reason: str) -> None:
        error = short_error(HeldBack(f"new content was not published because with it {reason}"))
        manifest[rec["id"]]["last_error"] = result["failed"][rec["id"]] = error
        result["changed"].remove(rec["id"])
        with _uninterrupted():
            write_manifest()

    def hold_back_all() -> None:
        for rec in reversed(changed):
            put(rec, new=False)
        for rec in changed:
            hold_back(rec, no_time)

    if out_of_time():
        hold_back_all()
        return
    first = gate()
    if first is None:
        return
    for rec in reversed(changed):
        put(rec, new=False)
    if out_of_time():
        hold_back_all()
        return
    base = gate()
    if base is not None:
        if out_of_time():  # the check without the new content did not finish in time: nothing is known of it
            hold_back_all()
            return
        for rec in changed:
            put(rec, new=True)
        result["gate"] = base
        return

    def split(group: list[dict], reason: str) -> None:
        """A group the gate fails with: a single source is held back, a larger group is tried again in halves."""
        if len(group) == 1:
            hold_back(group[0], reason)
            return
        half = len(group) // 2
        admit(group[:half])
        admit(group[half:])

    def admit(group: list[dict]) -> None:
        if out_of_time():
            for rec in group:
                hold_back(rec, no_time)
            return
        for rec in group:
            put(rec, new=True)
        reason = gate()
        if reason is not None:
            for rec in reversed(group):
                put(rec, new=False)
            split(group, reason)

    split(changed, first)


def same_page(old_page: str, new_page: str) -> bool:
    """True when two builds of the page differ at most in the footer, which gives the minute it was built."""
    def strip(page: str) -> str:
        return re.sub(r"<footer\b.*?</footer>", "", page, flags=re.S)
    return strip(old_page) == strip(new_page)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch every registry source and save what changed.")
    ap.add_argument("sources", nargs="*", help="source ids to fetch (default: all)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any source fails, other than in a publisher's "
                                                            "temporary outage")
    ap.add_argument("--raw", type=Path, help="also keep the raw responses of every source that changed, and of every "
                                             "source that failed, in this folder")
    ap.add_argument("--deadline-minutes", type=float,
                    help="stop reading once this many minutes have passed; sources not read by then keep their data")
    ap.add_argument("--check-page", action="store_true",
                    help="keep new content only if the page builds and the tests pass with it; hold back the sources "
                         "whose new content breaks them")
    ap.add_argument("--only-check-times-changed", type=Path, metavar="OLD_MANIFEST",
                    help="fetch nothing; exit 0 if data/manifest.json differs from OLD_MANIFEST only in check times, "
                         "1 otherwise")
    ap.add_argument("--same-page-as", type=Path, metavar="OLD_PAGE",
                    help="fetch nothing; exit 0 if the page built now differs from OLD_PAGE at most in its footer (the "
                         "minute it was built), 1 otherwise, as when the date in Sydney changes its text")
    args = ap.parse_args(argv)
    if args.same_page_as:
        from . import report
        old = args.same_page_as.read_text(encoding="utf-8") if args.same_page_as.exists() else ""
        return 0 if same_page(old, report.build()) else 1
    if args.only_check_times_changed:
        before = json.loads(args.only_check_times_changed.read_text() or "{}")
        path = DATA_ROOT / "manifest.json"
        after = json.loads(path.read_text()) if path.exists() else {}
        return 0 if only_check_times_differ(before, after) else 1
    deadline = args.deadline_minutes * 60 if args.deadline_minutes else None
    gate_seconds = None if deadline is None else deadline + GATE_SECONDS
    started = time.monotonic()
    # Each check is cut off at the time the run allows the checks, so the step ends inside its own limit.
    gate = (functools.partial(check_page_and_tests, until=None if gate_seconds is None else started + gate_seconds,
                              clock=time.monotonic) if args.check_page else None)
    result = run(args.sources or None, raw_root=args.raw, deadline_seconds=deadline, gate=gate,
                 gate_seconds=gate_seconds, clock=time.monotonic, started=started)
    print(f"changed: {', '.join(result['changed']) or 'none'}")
    print(f"unchanged: {len(result['unchanged'])}")
    if result.get("gate"):
        print(f"the page or the tests fail even without this run's new content: {result['gate']}", file=sys.stderr)
    for sid, err in result["failed"].items():
        print(f"failed: {sid}: {err}", file=sys.stderr)
        if os.environ.get("GITHUB_ACTIONS"):  # shown on the workflow run's summary page
            level = "warning" if sid in result["outages"] else "error"
            print(f"::{level} title=Source not read: {sid}::{err.replace('%', '%25').replace(chr(10), '%0A')}")
    return 1 if args.strict and set(result["failed"]) - set(result["outages"]) else 0


if __name__ == "__main__":
    sys.exit(main())

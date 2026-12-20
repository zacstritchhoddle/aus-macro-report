"""What the official documents say about each part of the economy, quoted word for word.

Sentences are read from the latest RBA monetary policy statement, the latest Treasury budget update and each ABS
release's key statistics and commentary. Each is filed under the report section whose terms it uses most, so the
section on inflation carries what the RBA, Treasury and the ABS said about inflation, beside the data.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .data import Data

SECTIONS = ("inflation", "labour", "activity", "external", "commodities", "policy", "budget")

# Terms that tie a sentence to a section, with a weight for how strongly each does.
TERMS: dict[str, dict[str, float]] = {
    "inflation": {"inflation": 2, "cpi": 2, "consumer price": 2, "trimmed mean": 2, "price": 1, "prices": 1,
                  "cost pressures": 1, "inflation expectations": 2},
    "labour": {"unemployment": 2, "labour": 2, "employment": 2, "employed": 2, "jobs": 2, "wage": 2, "wages": 2,
               "participation": 2, "hours worked": 2, "underemployment": 2, "compensation of employees": 1},
    "activity": {"gdp": 2, "economy": 1, "demand": 1, "consumption": 2, "household spending": 2, "investment": 1,
                 "activity": 1, "housing": 1, "dwelling": 1, "loan commitments": 2, "saving": 2, "productivity": 2,
                 "gross value added": 2, "profits": 1, "income": 1},
    "external": {"exports": 2, "imports": 2, "trade": 2, "current account": 3, "terms of trade": 3, "goods credits": 2,
                 "goods debits": 2, "trading partners": 2, "global": 1, "exchange rate": 2,
                 "international investment": 2, "balance on goods": 3},
    "commodities": {"commodity": 3, "commodities": 3, "iron ore": 3, "coal": 2, "lng": 2, "gas": 1, "oil": 1,
                    "gold": 2, "copper": 2, "lithium": 2, "base metals": 3, "bulk commodities": 3, "resources": 1,
                    "export earnings": 3, "mining": 1},
    "policy": {"cash rate": 3, "board": 1, "monetary policy": 3, "financial conditions": 2, "interest rate": 2,
               "mandate": 1, "restrictive": 1},
    "budget": {"budget": 3, "deficit": 1, "surplus": 1, "savings": 2, "receipts": 2, "payments": 1, "debt": 2,
               "fiscal": 2, "spending": 1, "tax": 1},
}

ABS_RELEASES = {"abs_cpi_release": "inflation", "abs_lf_release": "labour", "abs_wpi_release": "labour",
                "abs_na_release": "activity", "abs_lending_release": "policy", "abs_itgs_release": "external",
                "abs_bop_release": "external"}

PER_SOURCE = 3
RELEASE_QUOTES = 5  # a commodity release is the section's own source, so more of it is quoted

# A sentence that leans on the one before it reads wrongly on its own.
DEPENDENT = re.compile(r"^(however|this|these|that|those|it|they|accordingly|also|as a result|in addition)\b", re.I)
OUTLOOK = re.compile(r"per cent|%|forecast|expected|projected|outlook", re.I)
MONEY = re.compile(r"\$\d")


@dataclass(frozen=True)
class Quote:
    text: str
    publisher: str
    document: str
    date: str | None
    url: str
    heading: str | None = None
    period: str | None = None  # the period an ABS release reports, such as 2026-11 or 2026-Q3, as its page states it


def sentences(paragraph: str) -> list[str]:
    """Splits text into sentences at a full stop followed by a capital, keeping figures such as 4.85 whole."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z‘“'\"(])", paragraph.strip())
    return [p.strip() for p in parts if p.strip()]


def scores(text: str) -> dict[str, float]:
    low = text.lower()
    out = {}
    for section, terms in TERMS.items():
        total = sum(w * len(re.findall(r"\b" + re.escape(t) + r"\b", low)) for t, w in terms.items())
        if total:
            out[section] = total
    return out


def section_of(text: str) -> str | None:
    """The section a sentence belongs to: the one whose terms it uses most, the earlier in SECTIONS on a tie."""
    s = scores(text)
    if not s:
        return None
    best = max(s.values())
    return next(k for k in SECTIONS if s.get(k) == best)


def _file(out: dict[str, list[Quote]], items: list[Quote], cap: int = PER_SOURCE,
          only: str | None = None) -> None:
    counts: dict[str, int] = {}
    for q in items:
        if DEPENDENT.match(q.text):
            continue
        sec = only or section_of(q.text)
        if sec is None or counts.get(sec, 0) >= cap:
            continue
        counts[sec] = counts.get(sec, 0) + 1
        out[sec].append(q)


def collect(d: Data) -> dict[str, list[Quote]]:
    """Quotes for each section, in order: the RBA's latest statement, Treasury's latest update, then the ABS."""
    out: dict[str, list[Quote]] = {k: [] for k in SECTIONS}

    st = d.raw.get("rba_statement")
    if isinstance(st, dict):
        items = [Quote(s, "RBA", st["title"], st.get("date"), st["url"], sec.get("heading"))
                 for sec in st.get("sections", []) for para in sec.get("paragraphs", []) for s in sentences(para)]
        _file(out, items)

    tsy = treasury_document(d)
    if tsy:
        sid, doc = tsy
        items = [Quote(s, "Treasury", d.title(sid).removesuffix(", latest"), doc.get("release_date"),
                       doc.get("pdf_url") or d.url(sid))
                 for s in doc.get("sentences", []) if economic(s)]
        _file(out, items)

    icp = d.raw.get("rba_icp_release")
    if isinstance(icp, dict):
        items = [Quote(s, "RBA", icp["title"], icp.get("date"), icp["url"])
                 for para in icp.get("paragraphs", []) for s in sentences(para)]
        _file(out, items, cap=RELEASE_QUOTES, only="commodities")

    for sid, home in ABS_RELEASES.items():
        r = d.releases.get(sid)
        if r is None:
            continue
        doc = f"{r.title}, {r.reference_period}"
        items = [Quote(s, "ABS", doc, r.release_date, r.url, "Key statistics", r.period) for s in r.key_statistics]
        items += [Quote(c["text"], "ABS", doc, r.release_date, r.url, c["heading"], r.period) for c in r.commentary]
        _file(out, items, only=home)
    return out


def newest_treasury(d: Data, field: str) -> tuple[str, dict] | None:
    """The newer of the Budget and the Mid-Year Economic and Fiscal Outlook that has the given field. A document
    is newer when its latest outcome year is later, since a Budget page may give no release date. Between two
    documents with the same outcome year, the one with the later release date, or with none, is newer."""
    found = [((max(doc.get("outcome_years") or [""]), doc.get("release_date") or "9999"), sid, doc)
             for sid in ("treasury_budget", "treasury_myefo")
             if isinstance(doc := d.raw.get(sid), dict) and doc.get(field)]
    if not found:
        return None
    _, sid, doc = max(found, key=lambda x: x[0])
    return sid, doc


def treasury_document(d: Data) -> tuple[str, dict] | None:
    """The newer Treasury document that has text to quote."""
    return newest_treasury(d, "sentences")


def economic(text: str) -> bool:
    """True for a Treasury sentence about the economy or the budget position as a whole, rather than about one
    program: an outlook or outcome stated in per cent or as a forecast, or a budget total in dollars."""
    sec = section_of(text)
    if sec is None:
        return False
    if sec == "budget":
        return bool(MONEY.search(text) or OUTLOOK.search(text))
    return bool(OUTLOOK.search(text)) and max(scores(text).values()) >= 2

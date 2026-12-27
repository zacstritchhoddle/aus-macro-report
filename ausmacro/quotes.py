"""What the official documents say about each part of the economy, quoted word for word.

Sentences are read from the latest RBA monetary policy statement and the latest Treasury budget update. Each is filed
under the report section whose terms it uses most; report.statements picks the ones worth showing. A publisher's
account of its own figures (an ABS release, the RBA's commodity price release) is not quoted: checking it against the
same figures would test nothing.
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

# A sentence that leans on the one before it reads wrongly on its own.
DEPENDENT = re.compile(r"^(?:however|this|these|that|those|it|they|accordingly|also|as a result|in addition|but|and|"
                       r"nevertheless|meanwhile|alternatively|on the other hand|at the same time)\b|"
                       r"^(?:\S+ ){0,3}\S+, however,", re.I)
# The names of a document and of a body, which say nothing of what a sentence is about: 'the Board' still does.
NAMES = ((re.compile(r"\bstatements? on monetary policy\b"), ""), (re.compile(r"\bmonetary policy board\b"), "board"))
LONGEST = 45  # words; a longer sentence is slower to read than the data beside it
OUTLOOK = re.compile(r"per cent|%|forecast|expected|projected|outlook", re.I)
MONEY = re.compile(r"\$\d")
# A sentence about one program or measure rather than the economy: who must do what, from when, under what rule.
PROGRAM = re.compile(r"\bthe government\b|\bmust\b|\bfrom 1 (?:january|july)\b|\bmeasures?\b|\blicen[cs]es?\b|"
                     r"\bthresholds?\b|\bdiscounts?\b", re.I)
# A share of GDP stated for a budget aggregate ('gross debt ... 33.2 per cent of GDP') is about the budget.
OF_GDP = re.compile(r"\bof gdp\b", re.I)
FISCAL = re.compile(r"\b(?:debt|deficits?|surplus(?:es)?|receipts|payments|spending)\b", re.I)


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
    """How strongly a sentence uses each section's terms. 'GDP' in a budget aggregate's share of GDP counts for the
    budget, not for activity."""
    low = text.lower()
    for name, instead in NAMES:
        low = name.sub(instead, low)
    out = {}
    for section, terms in TERMS.items():
        total = sum(w * len(re.findall(r"\b" + re.escape(t) + r"\b", low)) for t, w in terms.items())
        if total:
            out[section] = total
    shares = len(OF_GDP.findall(low)) if FISCAL.search(low) else 0
    if shares:
        moved = TERMS["activity"]["gdp"] * shares
        out["activity"] = out.get("activity", 0) - moved
        out["budget"] = out.get("budget", 0) + moved
        if out["activity"] <= 0:
            del out["activity"]
    return out


def section_of(text: str) -> str | None:
    """The section a sentence belongs to: the one whose terms it uses most, the earlier in SECTIONS on a tie, except
    that a tie between activity and the budget goes to the budget when the sentence speaks of a budget aggregate (a
    deficit, debt, receipts, payments or spending)."""
    s = scores(text)
    if not s:
        return None
    best = max(s.values())
    tied = [k for k in SECTIONS if s.get(k) == best]
    if "activity" in tied and "budget" in tied and FISCAL.search(text):
        tied.remove("activity")
    return tied[0]


def collect(d: Data) -> dict[str, list[Quote]]:
    """Every sentence that reads on its own, by section: the RBA's latest statement, then Treasury's latest update."""
    found: list[Quote] = []
    st = d.raw.get("rba_statement")
    if isinstance(st, dict):
        found += [Quote(s, "RBA", d.short("rba_statement"), st.get("date"), st["url"], sec.get("heading"))
                  for sec in st.get("sections", []) for para in sec.get("paragraphs", []) for s in sentences(para)]
    if tsy := treasury_document(d):
        sid, doc = tsy
        found += [Quote(s, "Treasury", d.short(sid), doc.get("release_date"), doc.get("pdf_url") or d.url(sid))
                  for s in doc.get("sentences", []) if economic(s)]
    out: dict[str, list[Quote]] = {k: [] for k in SECTIONS}
    for q in found:
        section = section_of(q.text)
        if section and not DEPENDENT.match(q.text) and len(q.text.split()) <= LONGEST:
            out[section].append(q)
    return out


def newest_treasury(d: Data, field: str) -> tuple[str, dict] | None:
    """The newer of the Budget and the Mid-Year Economic and Fiscal Outlook that has the given field: the one released
    later. Every saved document has a release date (one whose date cannot be read is not saved); only between two
    documents with none, or the same, is the one with the later outcome year taken."""
    found = [((doc.get("release_date") or "", max(doc.get("outcome_years") or [""])), sid, doc)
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
    if sec != "budget" and PROGRAM.search(text):
        # A program measure ('exporters must hold a licence', 'replacing the CGT discount') is not an outlook for
        # the economy, whatever per cent figure it gives. Budget totals keep 'the Government's decision ...'.
        return False
    if sec == "budget":
        return bool(MONEY.search(text) or OUTLOOK.search(text))
    return bool(OUTLOOK.search(text)) and max(scores(text).values()) >= 2

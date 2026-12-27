"""Definitions of economic terms, read live from the issuing bodies' own glossaries.

config/terms.toml maps each term the report uses to the glossary entry that defines it. mark() finds the first use
of each term in a panel's text and makes it a button that opens the definition, quoted from the publisher's glossary
with a link to it. A term whose glossary entry can't be found is an error, so the page never shows a definition that
didn't come from its source.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import PROJECT_ROOT
from .fmt import esc

TERMS_PATH = PROJECT_ROOT / "config" / "terms.toml"
# Whole sentences are added while the definition stays within this many characters. The first sentence is always
# kept whole, however long, and anything left out is marked with an ellipsis, so a cut is never hidden.
LIMIT = 1200
CUT = "\u2026"
# A full stop ends a sentence only where the next sentence starts with a capital, so "e.g. balance" and "2.5" never
# split. Semicolons are not sentence ends: in a glossary they join the items of one list, which must stay together.
SENTENCE_END = re.compile(r"(?<=\.)\s+(?=[A-Z\u2018\u201c'\"(])")

# Uses of a term's words that mean something else, so the definition would be the wrong one: the RBA's mandate of
# "full employment" is not the ABS's count of employed people, Treasury's "underlying cash deficit" is not a balance
# of payments deficit, the "Monetary Policy Board" is a body and not the policy, and "credit" inside a series' own
# name in parentheses, such as "Lending rates (housing credit, outstanding, ...)", names a loan type, not the RBA's
# credit aggregates. A match inside one of these is passed over, and a later use of the term can still be marked.
OTHER_SENSES: dict[str, str] = {
    "employed": r"\bfull[- ]employment\b",
    "surplus_deficit": r"\b(?:cash|budget|fiscal)\s+(?:deficits?|surplus(?:es)?)\b",
    "monetary_policy": r"\bmonetary policy\s+(?:board|committee)\b",
    "housing_credit": r"\([^()]*\bcredit\b[^()]*\)",
}


@dataclass(frozen=True)
class Term:
    id: str
    term: str
    match: re.Pattern
    source: str
    entry: str
    mentions: str | None = None
    exclude: re.Pattern | None = None

    def find(self, text: str) -> re.Match | None:
        """The first use of the term in the text that is not part of a phrase with another meaning."""
        other = [m.span() for m in self.exclude.finditer(text)] if self.exclude else []
        for m in self.match.finditer(text):
            if not any(a <= m.start() and m.end() <= b for a, b in other):
                return m
        return None


@dataclass(frozen=True)
class Definition:
    term: Term
    text: str
    url: str
    source_title: str
    publisher: str


def terms(path: Path = TERMS_PATH) -> list[Term]:
    raw = tomllib.loads(path.read_text())
    return [Term(k, v["term"], re.compile(v["match"], re.I), v["source"], v["entry"], v.get("mentions"),
                 re.compile(OTHER_SENSES[k], re.I) if k in OTHER_SENSES else None)
            for k, v in raw.items()]


def excerpt(text: str, mentions: str | None = None, limit: int = LIMIT) -> str:
    """The publisher's own sentences, whole: those that mention a phrase when one is given (or every sentence, when
    none does), then whole sentences up to the limit. A sentence is split only at a full stop, so a list joined by
    semicolons stays whole. A sentence that only introduces a list (ending in a colon) is left out, since its list
    may not follow. Wherever a sentence is left out, an ellipsis shows the cut."""
    pieces = [p.strip() for p in SENTENCE_END.split(text) if p.strip()]
    keep = [i for i, p in enumerate(pieces) if mentions and mentions.lower() in p.lower()] or list(range(len(pieces)))
    keep = [i for i in keep if not pieces[i].rstrip(" .;").endswith(":")] or keep[:1]
    kept: list[int] = []
    for i in keep:
        if kept and sum(len(pieces[k]) + 1 for k in kept) + len(pieces[i]) > limit:
            break
        kept.append(i)
    parts: list[str] = []
    for n, i in enumerate(kept):
        p = pieces[i]
        if p.endswith((";", ",", ":")):
            p = p[:-1]
        if not p.endswith((".", "?", "!")):
            p += "."
        if (i > kept[n - 1] + 1) if n else i > 0:
            parts.append(CUT)
        parts.append(p)
    if kept and kept[-1] < len(pieces) - 1:
        parts.append(CUT)
    return " ".join(parts)


def definitions(raw: dict, registry: dict) -> dict[str, Definition]:
    """Every term's definition from the fetched glossaries. Raises KeyError naming the term when its glossary or
    entry is missing."""
    out = {}
    for t in terms():
        page = raw.get(t.source)
        if not isinstance(page, dict) or t.entry not in page.get("entries", {}):
            raise KeyError(f"no definition for {t.id!r}: {t.source} has no entry {t.entry!r}")
        src = registry[t.source]
        out[t.id] = Definition(t, excerpt(page["entries"][t.entry]["definition"], t.mentions), page["url"],
                               src.title, src.publisher)
    return out


class Glossary:
    """Turns the first use of each defined term in a panel into a button that opens its definition."""

    def __init__(self, defs: dict[str, Definition]):
        self.defs = defs
        self.used: dict[str, list[str]] = {}  # each term used, with every heading its card needs
        self.seen: set[str] = set()
        # Longer patterns first, so 'trimmed mean' is found before 'inflation' within it.
        self.order = sorted(defs.values(), key=lambda d: -len(d.term.match.pattern))

    def scope(self) -> None:
        """Start a new panel: each panel gives a term its button on its own first use."""
        self.seen = set()

    def mark(self, html: str) -> str:
        """Marks the first use of each term in the text parts of an HTML fragment that this panel hasn't marked."""
        parts = re.split(r"(<[^>]+>)", html)
        inside = 0
        for i, part in enumerate(parts):
            if part.startswith("<"):
                if re.match(r"<(button|a)\b", part):
                    inside += 1
                elif re.match(r"</(button|a)>", part):
                    inside -= 1
                continue
            if not inside and part.strip():
                parts[i] = self._mark_text(part)
        return "".join(parts)

    def _mark_text(self, text: str) -> str:
        spans: list[tuple[int, int, str]] = []
        for d in self.order:
            tid = d.term.id
            if tid in self.seen:
                continue
            m = d.term.find(text)
            if m and not any(a < m.end() and m.start() < b for a, b, _ in spans):
                spans.append((m.start(), m.end(), tid))
                self.seen.add(tid)
                self._card(tid, text[m.start():m.end()])
        for a, b, tid in sorted(spans, reverse=True):
            card = self._card(tid, text[a:b])
            text = (text[:a] + f'<button type="button" class="term" popovertarget="{card}" aria-controls="{card}" '
                    f'aria-expanded="false" data-g="{tid}">{text[a:b]}</button>' + text[b:])
        return text

    def _card(self, tid: str, words: str) -> str:
        """The id of the card these words open. It is headed with the publisher's term when the words are part of it
        ('cash rate' in 'Cash rate target'), and otherwise with the words themselves, so a card never seems to define
        something the reader did not tap."""
        term = self.defs[tid].term.term
        heading = term if words.lower() in term.lower() else words[0].upper() + words[1:]
        headings = self.used.setdefault(tid, [])
        if heading not in headings:
            headings.append(heading)
        n = headings.index(heading)
        return f"g-{tid}" + (f"-{n + 1}" if n else "")

    def popovers(self) -> str:
        out = []
        for tid, heading in ((tid, h) for tid, headings in self.used.items() for h in headings):
            d = self.defs[tid]
            card = self._card(tid, heading)
            own = "" if heading == d.term.term else (
                f'<div class="gown">The {esc(d.publisher)} calls this “{esc(d.term.term)}”.</div>')
            out.append(f'<div class="gpop" id="{card}" popover role="dialog" aria-labelledby="{card}-t">'
                       f'<button type="button" class="gclose" popovertarget="{card}" popovertargetaction="hide" '
                       f'aria-label="Close"><span aria-hidden="true">×</span></button>'
                       f'<div class="gterm" id="{card}-t">{esc(heading)}</div>{own}<p>{esc(d.text)}</p>'
                       f'<a href="{esc(d.url)}">Source: {esc(d.publisher)}, {esc(d.source_title)}</a></div>')
        return "".join(out)

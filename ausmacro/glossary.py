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
LIMIT = 600


@dataclass(frozen=True)
class Term:
    id: str
    term: str
    match: re.Pattern
    source: str
    entry: str
    mentions: str | None = None


@dataclass(frozen=True)
class Definition:
    term: Term
    text: str
    url: str
    source_title: str
    publisher: str


def terms(path: Path = TERMS_PATH) -> list[Term]:
    raw = tomllib.loads(path.read_text())
    return [Term(k, v["term"], re.compile(v["match"], re.I), v["source"], v["entry"], v.get("mentions"))
            for k, v in raw.items()]


def excerpt(text: str, mentions: str | None = None, limit: int = LIMIT) -> str:
    """The publisher's own sentences: those that mention a phrase when one is given, then whole sentences up to the
    limit. A sentence that only introduces a list (ending in a colon) is left out, since its list may not follow."""
    pieces = [p.strip() for p in re.split(r"(?<=[.;])\s+", text) if p.strip()]
    if mentions:
        pieces = [p for p in pieces if mentions.lower() in p.lower()] or pieces
    pieces = [p for p in pieces if not p.rstrip(" .;").endswith(":")]
    kept: list[str] = []
    for p in pieces:
        if kept and sum(len(k) + 1 for k in kept) + len(p) > limit:
            break
        kept.append(p)
    out = " ".join(kept)
    return out[:-1] + "." if out.endswith((";", ",")) else (out if out.endswith(".") else out + ".")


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
        self.used: list[str] = []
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
            m = d.term.match.search(text)
            if m and not any(a < m.end() and m.start() < b for a, b, _ in spans):
                spans.append((m.start(), m.end(), tid))
                self.seen.add(tid)
                if tid not in self.used:
                    self.used.append(tid)
        for a, b, tid in sorted(spans, reverse=True):
            text = (text[:a] + f'<button type="button" class="term" popovertarget="g-{tid}" aria-controls="g-{tid}" '
                    f'aria-expanded="false" data-g="{tid}">{text[a:b]}</button>' + text[b:])
        return text

    def popovers(self) -> str:
        out = []
        for tid in self.used:
            d = self.defs[tid]
            out.append(f'<div class="gpop" id="g-{tid}" popover role="dialog" aria-labelledby="g-{tid}-t">'
                       f'<button type="button" class="gclose" popovertarget="g-{tid}" popovertargetaction="hide" '
                       f'aria-label="Close"><span aria-hidden="true">×</span></button>'
                       f'<div class="gterm" id="g-{tid}-t">{esc(d.term.term)}</div><p>{esc(d.text)}</p>'
                       f'<a href="{esc(d.url)}">Source: {esc(d.publisher)}, {esc(d.source_title)}</a></div>')
        return "".join(out)

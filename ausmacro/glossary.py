"""Glossary terms shown as tap-to-open definitions.

Definitions live in config/glossary.json, one entry per term, each with the official page it is drawn from.
The writer marks a term with G("trimmed_mean", "trimmed mean"). The first use on the page becomes a button that
opens the definition, later uses stay plain text, and popovers() renders one definition per term used.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import PROJECT_ROOT
from .fmt import esc

GLOSSARY_PATH = PROJECT_ROOT / "config" / "glossary.json"


def load(path: Path = GLOSSARY_PATH) -> dict[str, dict]:
    return {e["id"]: e for e in json.loads(path.read_text())}


def in_sentence(term: str) -> str:
    """'Trimmed mean' reads 'trimmed mean' mid sentence. Proper names and acronyms keep their capitals."""
    words = [w for w in term.split() if not w.startswith("(")]
    if len(term) > 1 and term[1].islower() and not any(w[0].isupper() for w in words[1:]):
        return term[0].lower() + term[1:]
    return term


class Glossary:
    def __init__(self, entries: dict[str, dict] | None = None):
        self.entries = entries if entries is not None else load()
        self.used: list[str] = []
        self.seen: set[str] = set()

    def scope(self) -> None:
        """Start a new panel: each panel gives a term its definition button on its own first use."""
        self.seen = set()

    def __call__(self, gid: str, text: str | None = None) -> str:
        e = self.entries[gid]  # KeyError means a term without a definition
        label = esc(text or in_sentence(e["term"]))
        if gid in self.seen:
            return label
        self.seen.add(gid)
        if gid not in self.used:
            self.used.append(gid)
        return (f'<button type="button" class="term" popovertarget="g-{gid}" aria-controls="g-{gid}" '
                f'aria-expanded="false" data-g="{gid}">{label}</button>')

    def popovers(self) -> str:
        out = []
        for gid in self.used:
            e = self.entries[gid]
            out.append(f'<div class="gpop" id="g-{gid}" popover role="dialog" aria-labelledby="g-{gid}-t">'
                       f'<button type="button" class="gclose" popovertarget="g-{gid}" popovertargetaction="hide" aria-label="Close">'
                       f'<span aria-hidden="true">×</span></button>'
                       f'<div class="gterm" id="g-{gid}-t">{esc(e["term"])}</div><p>{esc(e["definition"])}</p>'
                       f'<a href="{esc(e["url"])}">Source: {esc(e["source_title"])}</a></div>')
        return "".join(out)

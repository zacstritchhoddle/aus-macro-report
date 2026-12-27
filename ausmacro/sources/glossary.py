"""Glossary entries read from the publishers' own glossary pages.

The RBA glossary lists each term as a link followed by a dash and its definition. ABS glossaries, in methodology
pages and in Concepts, Sources and Methods, give each term as a heading followed by its definition.
"""
from __future__ import annotations

import html
import re

TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")
BEFORE_MARK = re.compile(r" (?=[,.;:)])")  # the space an inline tag leaves when it closes just before the mark
# A list item that already leads into the next one, so no semicolon is added after it.
LEADS_ON = (":", "; and", "; or", "; plus")
MAX_CHARS = 3000


def _text(fragment: str) -> str:
    text = html.unescape(TAG.sub(" ", fragment)).replace("\u200b", "")
    return BEFORE_MARK.sub("", SPACE.sub(" ", text)).strip()


def _key(term: str) -> str:
    return SPACE.sub(" ", html.unescape(term).replace("\u200b", "")).strip().lower()


def _trim(text: str) -> str:
    """Whole sentences up to MAX_CHARS, so a long entry still reads as the publisher wrote it."""
    if len(text) <= MAX_CHARS:
        return text
    kept: list[str] = []
    for piece in re.split(r"(?<=[.;:])\s+", text):
        if kept and sum(len(k) + 1 for k in kept) + len(piece) > MAX_CHARS:
            break
        kept.append(piece)
    # A piece that ends in a colon or a semicolon belongs to a list, and cut short it reads as unfinished, so the
    # excerpt ends at the last full sentence.
    while len(kept) > 1 and not kept[-1].rstrip().endswith("."):
        kept.pop()
    out = " ".join(kept)
    return out[:-1] + "." if out.endswith((";", ",")) else out


def rba(page: str) -> dict[str, dict[str, str]]:
    """{lower-case term: {"term", "definition"}} from the RBA glossary page."""
    out = {}
    for item in re.findall(r"<li[^>]*>(.*?)</li>", page, re.S):
        m = re.search(r'class="glossary-term">(.*?)</a>\s*(?:&ndash;|–|-)\s*(.*)', item, re.S)
        if m:
            term = _text(m.group(1))
            out[_key(term)] = {"term": term, "definition": _trim(_text(m.group(2)))}
    return out


def abs_headings(page: str, section: str = "Glossary") -> dict[str, dict[str, str]]:
    """{lower-case term: {"term", "definition"}} from an ABS glossary, where each term is an h4 (or, in some
    Concepts, Sources and Methods chapters, an h3) followed by its definition.

    Only the named section is read: from its heading to the next section heading (h2, or h1 when the heading is
    the page's title), or to the end of the page's main text (the first aside or footer after it), whichever comes
    first. Methodology pages go on after the glossary with dated notes on the history of the series, and pages end
    with a box of print and edition links, none of which are glossary entries."""
    body = _section(page, section)
    if body is None:
        return {}
    # A page can use the other heading level elsewhere (for a citation box, say), so both are read and the level
    # that yields more entries is the glossary's.
    return max((_entries(body, level) for level in ("h4", "h3")), key=len)


def _section(page: str, section: str) -> str | None:
    """The part of the page under the section's heading. A page that never names the glossary is read whole, up to
    its first aside or footer."""
    name = re.escape(section)
    heading = re.search(rf"<(h[1-3])\b[^>]*>\s*(?:<[^>]+>\s*)*{name}\s*(?:<[^>]+>\s*)*</\1>", page, re.I)
    if heading:
        # Under a page title (h1) the section runs to the next h1; under an h2 or h3 it runs to the next h1 or h2,
        # since terms and their sub-headings can be h3 and h4.
        top = min(int(heading.group(1)[1]), 2)
        start = heading.end()
        end = re.compile(rf"<h[1-{top}]\b|<(?:aside|footer)\b", re.I).search(page, start)
    elif (start := page.find(f">{section}<")) >= 0:
        end = re.compile(r"<h2\b|<(?:aside|footer)\b", re.I).search(page, start + 1)
    elif section == "Glossary":
        start, end = 0, re.compile(r"<(?:aside|footer)\b", re.I).search(page)
    else:
        return None
    return page[start: end.start() if end else len(page)]


def _entries(body: str, level: str) -> dict[str, dict[str, str]]:
    parts = re.split(rf"<{level}[^>]*>(.*?)</{level}>", body, flags=re.S)
    out = {}
    for i in range(1, len(parts) - 1, 2):
        term = _text(parts[i])
        content = re.split(r"<h[1-3][^>]*>", parts[i + 1])[0]
        paras = re.findall(r"<(p|li)[^>]*>(.*?)</\1>", content, re.S)
        text = ""
        for tag, frag in paras:
            piece = _text(frag)
            if not piece:
                continue
            if tag == "li":
                if not text:
                    text = piece.rstrip(";.")
                else:
                    text += (" " if text.endswith(LEADS_ON) else "; ") + piece.rstrip(";.")
            else:
                if text and not text.endswith((".", ":")):
                    text += "."
                text = f"{text} {piece}".strip()
            if len(text) > MAX_CHARS:
                break
        if term and text:
            out[_key(term)] = {"term": term, "definition": _trim(text)}
    return out

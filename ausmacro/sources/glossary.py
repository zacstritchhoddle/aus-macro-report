"""Glossary entries read from the publishers' own glossary pages.

The RBA glossary lists each term as a link followed by a dash and its definition. ABS glossaries, in methodology
pages and in Concepts, Sources and Methods, give each term as a heading followed by its definition.
"""
from __future__ import annotations

import html
import re

TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")
MAX_CHARS = 3000


def _text(fragment: str) -> str:
    text = html.unescape(TAG.sub(" ", fragment)).replace("\u200b", "")
    return SPACE.sub(" ", text).replace(" ,", ",").replace(" .", ".").replace(" ;", ";").strip()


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
    Concepts, Sources and Methods chapters, an h3) followed by its definition."""
    start = page.find(f">{section}<")
    if start < 0 and section != "Glossary":
        return {}
    body = page[start:] if start >= 0 else page
    if section != "Glossary":
        # A named section ends where the next section heading of the same level begins.
        end = re.search(r"<h2[^>]*>", body[1:])
        body = body[: end.start() + 1] if end else body
    # A page can use the other heading level elsewhere (for a citation box, say), so both are read and the level
    # that yields more entries is the glossary's.
    return max((_entries(body, level) for level in ("h4", "h3")), key=len)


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
                    text += (" " if text.endswith(":") else "; ") + piece.rstrip(";.")
            else:
                if text and not text.endswith((".", ":")):
                    text += "."
                text = f"{text} {piece}".strip()
            if len(text) > MAX_CHARS:
                break
        if term and text:
            out[_key(term)] = {"term": term, "definition": _trim(text)}
    return out

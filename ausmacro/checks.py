"""Confidence wording and claim checks. Pure functions."""
from __future__ import annotations


def no_clear_change(low: float, high: float) -> bool:
    """A month's change is 'no clear change' when its 95% range includes zero."""
    return low <= 0 <= high


def quote_found(quote: str, document: str) -> bool:
    return " ".join(quote.split()) in " ".join(document.split())


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG 2 contrast ratio between two hex colours."""
    def lum(h: str) -> float:
        h = h.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)

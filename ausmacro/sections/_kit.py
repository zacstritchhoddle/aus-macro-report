"""Shared helpers handed to each section's build()."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..fmt import MINUS


@dataclass
class Kit:
    G: Callable          # glossary term
    cite: Callable       # side citations
    fig: Callable        # figure with views
    V: Callable          # one figure view
    url: dict            # registry urls
    title: dict          # registry titles


def fraction(s: str) -> float:
    """Treasury prints forecasts as '1 1/2', '5' or '3 1/4'."""
    parts = s.split()
    whole = float(parts[0]) if "/" not in parts[0] else 0.0
    frac = next((p for p in parts if "/" in p), None)
    if frac:
        a, b = frac.split("/")
        whole += float(a) / float(b)
    return whole


def fdec(x: float) -> str:
    """A Treasury forecast (printed by Treasury as a fraction such as 1 3/4) as a decimal: 1.75, 1.5, 5.0."""
    t = f"{x:.2f}"
    return t[:-1] if t.endswith("0") else t


def bn(x_million: float) -> str:
    """A$ million to '$37.7 billion' with a true minus sign."""
    v = x_million / 1000
    return (MINUS if v < 0 else "") + f"${abs(v):.1f} billion"


def bn_short(v: float) -> str:
    return (MINUS if v < 0 else "") + f"${abs(v):.1f}b"

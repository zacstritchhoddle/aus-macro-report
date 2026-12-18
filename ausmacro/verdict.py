"""Sets the latest data beside an official sentence.

For each quoted sentence this finds the indicator it is about, reads what kind of claim it makes (a forecast, a
direction of change, a level against the inflation target, or a figure) and checks that claim against the latest
data. The rules are deliberately narrow: a sentence the data cannot settle is labelled as such rather than guessed at.
"""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass

from . import story
from .data import Data, Series, target_band
from .quotes import Quote

# Indicator names as the documents write them, most specific first. "growth" series are read as a rate of growth,
# so "rose" means the value is above zero. "level" series are read as a level, so "rose" means the value went up.
SUBJECTS: list[tuple[str, str, str]] = [
    (r"trimmed mean", "cpi_m_999902", "level"),
    (r"weighted median", "cpi_m_999903", "level"),
    (r"underlying inflation", "cpi_m_999902", "level"),
    (r"headline inflation|\bcpi\b|consumer price index|inflation", "cpi_m_10001", "level"),
    (r"unemployment rate", "unemployment_rate", "level"),
    (r"employment[- ]to[- ]population", "employment_to_population", "level"),
    (r"participation rate", "participation_rate", "level"),
    (r"real wage", "real_wpi", "level"),
    (r"wage price index|\bwpi\b|wages|labour costs", "wpi", "level"),
    (r"household saving", "saving_ratio", "level"),
    (r"terms of trade", "tot_q", "growth"),
    (r"business investment", "business_investment_q", "growth"),
    (r"hours worked", "hours_q", "growth"),
    (r"loan commitments", "new_loans_q", "growth"),
    (r"current account", "current_account", "balance"),
    (r"balance on goods", "goods_balance", "balance"),
    (r"\bgdp\b|gross domestic product|the australian economy|economic growth", "gdp_q", "growth"),
    (r"cash rate", "cash_rate", "level"),
]

FORECAST = re.compile(r"\b(expected|forecast|projected|will|is set to|are set to|outlook|anticipated|likely to|"
                      r"by the end of|next year|in coming)\b", re.I)
CAUSE = re.compile(r"\b(because|reflecting|reflects|driven by|due to|as a result of|weighing on|weigh on|"
                   r"supported by|caused by|led by)\b", re.I)
UP = re.compile(r"\b(rose|risen|rise|rising|increased|increase|higher|grew|growth in|up|strong|strengthened|"
                r"accelerated|picked up|widened)\b", re.I)
DOWN = re.compile(r"\b(fell|fallen|fall|falling|declined|decreased|decrease|lower|eased|easing|weakened|softening|"
                  r"softened|slowed|slowing|contracted|narrowed|moderate|moderated)\b", re.I)
FLAT = re.compile(r"\b(remained|unchanged|steady|held|stable)\b", re.I)
ELEVATED = re.compile(r"\b(elevated|too high|above (the )?(levels consistent with the )?(inflation )?target)\b", re.I)
FIGURE = re.compile(r"(-?\d+(?:\.\d+)?)\s*([¼½¾])?\s*(?:%|per cent)")
FRACTION = {"¼": 0.25, "½": 0.5, "¾": 0.75}


@dataclass(frozen=True)
class Verdict:
    kind: str  # "consistent", "inconsistent", "forecast" or "context"
    text: str
    series: str | None = None

    @property
    def label(self) -> str:
        return {"consistent": "Matches the data", "inconsistent": "Not what the latest data show",
                "forecast": "A forecast: not testable yet", "context": "Latest data"}[self.kind]


def subject(text: str, d: Data) -> tuple[Series, str, int] | None:
    """The first indicator the sentence names, how to read it, and where its name ends in the sentence."""
    low = text.lower()
    hits = []
    for pattern, key, mode in SUBJECTS:
        m = re.search(pattern, low)
        if m and key in d.series:
            hits.append((m.start(), m.end(), key, mode))
    if not hits:
        return None
    _, end, key, mode = min(hits)
    return d.series[key], mode, end


def predicate(text: str, start: int) -> str:
    """What the sentence says about its subject: the words after the subject's name, up to the end of the clause."""
    rest = text[start:]
    cut = re.search(r",|;|\band\b|\bbut\b|\bwhile\b|\bwhich\b", rest)
    return rest[: cut.start()] if cut else rest


def figures(text: str) -> list[tuple[float, int]]:
    """Per cent figures in a sentence with the decimal places they are written to. 5¼ per cent is (5.25, 2)."""
    out = []
    for m in FIGURE.finditer(text):
        v = float(m.group(1))
        dp = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
        if m.group(2):
            v += FRACTION[m.group(2)]
            dp = 2
        out.append((v, dp))
    return out


def released_after(s: Series, d: Data, date: str | None) -> bool:
    """True when the latest value was published after the document was."""
    if not date:
        return False
    release = d.registry[s.source].get("release") if s.source in d.registry else None
    r = d.releases.get(release) if release else None
    return bool(r and r.release_date and r.release_date > date)


def latest_text(s: Series, mode: str) -> str:
    if mode == "growth":
        return f"{story.mid(s.name)} {_growth_words(s, s.latest)}"
    if mode == "balance":
        v = s.last
        return f"{story.mid(s.name)} was a {'surplus' if v > 0 else 'deficit'} of {story.money(v)} in {story.period(s.latest)}"
    return story.moved(s)


def _growth_words(s: Series, p: str) -> str:
    v = s.values[p]
    word = "grew" if v > 0 else ("fell" if v < 0 else "was flat")
    return f"{word} {story.pct(abs(v), s.decimals)} in {story.period(p)}" if v else f"was flat in {story.period(p)}"


def claimed_direction(text: str) -> int | None:
    up, down, flat = bool(UP.search(text)), bool(DOWN.search(text)), bool(FLAT.search(text))
    if flat and not (up or down):
        return 0
    if up != down:
        return 1 if up else -1
    return None


def as_at(s: Series, d: Data, date: str | None) -> Series:
    """The series as it stood when a document was published: without a latest value released after it."""
    if released_after(s, d, date) and s.previous:
        return dataclasses.replace(s, values={p: s.values[p] for p in s.periods[:-1]})
    return s


def _test(claim_text: str, s: Series, mode: str, d: Data) -> str | None:
    """'consistent', 'inconsistent' or None for a claim about a series as it stood."""
    stated = figures(claim_text)
    for v, dp in stated:
        if mode != "balance" and any(round(abs(s.values[p]), dp) == round(abs(v), dp) for p in s.periods[-3:]):
            return "consistent"
    # A figure that matches none of the series' recent values measures something else, such as a monthly or
    # quarterly change beside an annual series, so the direction alone can't confirm it.
    if stated and mode != "balance":
        return None
    if ELEVATED.search(claim_text) and s.key.startswith("cpi_m_"):
        where = story.against_band(s.last, target_band(d))
        if where:
            return "consistent" if where == "above" else "inconsistent"
    claimed = claimed_direction(claim_text)
    if claimed is None or not s.previous:
        return None
    if mode == "growth":
        actual = (s.last > 0) - (s.last < 0)
    elif mode == "balance":
        actual = story.direction(s, s.previous, s.latest) * (1 if s.last > 0 else -1)
    else:
        actual = story.direction(s, s.previous, s.latest)
    return "consistent" if actual == claimed else "inconsistent"


def check(q: Quote, d: Data, section: str | None = None) -> Verdict | None:
    """The data's verdict on one quoted sentence, or None when no series in the report covers it.

    A claim about the past is tested against the data as they stood when the document was published. When newer
    data have come out since, the verdict says what they show as well. A forecast is never marked right or wrong,
    and the part of a sentence before its forecast is tested on its own.
    """
    if section == "budget":
        return None
    found = subject(q.text, d)
    if found is None:
        return None
    s, mode, end = found
    then = as_at(s, d, q.date)
    newer = then is not s
    cause = " The data show the change, not what caused it." if CAUSE.search(q.text) else ""
    band = target_band(d)

    def reading(x: Series) -> str:
        text = latest_text(x, mode)
        if x.key.startswith("cpi_m_") and band and ELEVATED.search(q.text):
            text += f", {story.against_band(x.last, band)} the {story.band_text(band)} target band"
        return text

    forecast = FORECAST.search(q.text)
    said = predicate(q.text, end)
    if forecast and forecast.start() >= end:
        said = said[: max(0, forecast.start() - end)]
    result = _test(said, then, mode, d) if said.strip() and not (forecast and forecast.start() < end) else None
    # A figure stated anywhere before a forecast still counts, such as 'leave the cash rate target unchanged at 4.85'.
    if result is None and not forecast:
        result = _test(q.text[end:], then, mode, d) if figures(q.text[end:]) else None

    parts = [story.sentence(reading(then))]
    if newer:
        parts.append(story.sentence(f"since then, {reading(s)}"))
    if forecast:
        parts.append("The forecast in this sentence can be tested when the period it covers is published.")
    text = " ".join(parts) + cause
    if result:
        return Verdict(result, text, s.key)
    return Verdict("forecast" if forecast else "context", text, s.key)

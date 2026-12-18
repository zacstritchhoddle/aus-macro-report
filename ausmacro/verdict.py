"""Sets the latest data beside an official sentence.

For each quoted sentence this finds the indicator it is about, reads what kind of claim it makes (a forecast, a
direction of change, a level against the inflation target, or a figure) and checks that claim against the latest
data. The rules are deliberately narrow: a sentence the data cannot settle is labelled as such rather than guessed at.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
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
    (r"terms of trade", "tot", "level"),
    (r"business investment", "business_investment_q", "growth"),
    (r"hours worked", "hours_q", "growth"),
    (r"owner[- ]occupier loan", "new_loans_owner_occupier_q", "growth"),
    (r"investor loan", "new_loans_investor_q", "growth"),
    (r"loan commitments", "new_loans_q", "growth"),
    (r"current account", "current_account", "balance"),
    (r"balance on goods", "goods_balance", "balance"),
    (r"\bgdp\b|gross domestic product|the australian economy|economic growth", "gdp_q", "growth"),
    (r"cash rate", "cash_rate", "level"),
]

# The RBA publishes its commodity price indexes to one decimal place, so a change calculated from them can differ by
# 0.1 from the change its release states.
ROUNDED_LEVELS = {"rba_commodity_prices"}

# In the commodities section 'the index' is the RBA's Index of Commodity Prices, which the RBA reports in SDR terms
# unless it says otherwise. Export groups are shown for context only: the documents speak of financial years or
# single commodities, which the ABS's monthly groups don't measure exactly.
COMMODITY_SUBJECTS: list[tuple[str, str, str]] = [
    (r"spot prices", "icp_m_AIS_SDR", "growth"),
    (r"over the (past )?year", "icp_y_AI_SDR", "growth"),
    (r"australian dollar terms|a\$ terms", "icp_m_AI_AD", "growth"),
    (r"\bthe index\b|commodity prices", "icp_m_AI_SDR", "growth"),
    (r"non-rural", "icp_m_NR_SDR", "growth"),
    (r"(?<!non-)\brural\b", "icp_m_RC_SDR", "growth"),
    (r"base metals", "icp_m_BM_SDR", "growth"),
    (r"bulk commodities", "icp_m_BC_SDR", "growth"),
    (r"iron ore|metal ores", "exports_1400", "context"),
    (r"\bcoal\b", "exports_1450", "context"),
    (r"\blng\b|\bgas\b|mineral fuels", "exports_1500", "context"),
    (r"\bgold\b", "exports_1900", "context"),
    (r"\bmetals\b", "exports_1550", "context"),
    (r"export earnings|export values", "exports_1000", "context"),
]

FORECAST = re.compile(r"(?<!than )(?<!previously )\b(expected|forecast|projected|will|is set to|are set to|outlook|"
                      r"anticipated|likely to|by the end of|next year|in coming)\b", re.I)
TREND = re.compile(r"\btrend terms\b", re.I)
SIZE = re.compile(r"\b(widened|narrowed|larger|smaller)\b", re.I)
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


def subject(text: str, d: Data, section: str | None = None) -> tuple[Series, str, int] | None:
    """The first indicator the sentence names, how to read it, and where its name ends in the sentence."""
    low = text.lower()
    hits = []
    for pattern, key, mode in (COMMODITY_SUBJECTS if section == "commodities" else []) + SUBJECTS:
        m = re.search(pattern, low)
        if m and key in d.series:
            hits.append((m.start(), m.end(), key, mode))
    if not hits:
        return None
    _, end, key, mode = min(hits, key=lambda h: h[0])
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
    if mode == "context" and s.unit == "$m":
        text = f"{story.mid(s.name)} came to {story.money(s.last)} in {story.period(s.latest)}"
        ago = s.year_ago()
        if ago:
            change = s.diff(ago, s.latest)
            text += f", {story.pct(abs(change))} {'more' if change > 0 else 'less'} than a year earlier"
        return text
    return story.moved(s)


def _growth_words(s: Series, p: str) -> str:
    v = s.values[p]
    word = "grew" if v > 0 else ("fell" if v < 0 else "was flat")
    when = f"over the year to {story.period(p)}" if s.basis.startswith("year-ended") else f"in {story.period(p)}"
    return f"{word} {story.pct(abs(v), s.decimals)} {when}" if v else f"was flat {when}"


def claimed_direction(text: str) -> int | None:
    up, down, flat = bool(UP.search(text)), bool(DOWN.search(text)), bool(FLAT.search(text))
    if flat and not (up or down):
        return 0
    if up != down:
        return 1 if up else -1
    return None


def period_end(p: str) -> dt.date:
    """The last day of a period: 2026-10, 2026-Q3 or 2026-12-17."""
    if "-Q" in p:
        y, q = p.split("-Q")
        y, m = int(y), int(q) * 3
    elif len(p) == 7:
        y, m = int(p[:4]), int(p[5:])
    else:
        return dt.date.fromisoformat(p)
    return dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)


def as_at(s: Series, d: Data, date: str | None) -> Series:
    """The series as it stood when a document was published. When the latest value came out after the document, the
    time from the end of a period to its release is taken from the latest release, and every period that would not
    yet have been published by the document's date is dropped."""
    if not (released_after(s, d, date) and s.previous):
        return s
    release = d.releases[d.registry[s.source].get("release")]
    lag = dt.date.fromisoformat(release.release_date) - period_end(s.latest)
    cutoff = dt.date.fromisoformat(date)
    kept = {p: v for p, v in s.values.items() if period_end(p) + lag <= cutoff}
    return dataclasses.replace(s, values=kept) if len(kept) >= 2 else s


def _test(claim_text: str, s: Series, mode: str, d: Data) -> str | None:
    """'consistent', 'inconsistent' or None for a claim about a series as it stood."""
    if mode == "context":
        return None
    claimed = claimed_direction(claim_text)
    if mode == "growth":
        actual = (s.last > 0) - (s.last < 0)
    elif mode == "balance" and SIZE.search(claim_text):
        actual = story.direction(s, s.previous, s.latest) * (1 if s.last > 0 else -1) if s.previous else None
    else:
        actual = story.direction(s, s.previous, s.latest) if s.previous else None
    stated = figures(claim_text)
    if stated and mode != "balance":
        # A figure must be the latest value. One that isn't measures something else, such as a monthly change
        # beside an annual series, so the sentence is shown with the data but not judged.
        if not any(_near(s, v, dp) for v, dp in stated):
            return None
        return "inconsistent" if claimed is not None and actual is not None and claimed != actual else "consistent"
    if ELEVATED.search(claim_text) and s.key.startswith("cpi_m_"):
        where = story.against_band(s.last, target_band(d))
        if where:
            return "consistent" if where == "above" else "inconsistent"
    if claimed is None or actual is None:
        return None
    return "consistent" if actual == claimed else "inconsistent"


def _near(s: Series, v: float, dp: int) -> bool:
    """A stated figure is the latest value at the places it is written to, within 0.1 for series calculated from
    rounded index levels."""
    gap = abs(round(abs(s.last), dp) - round(abs(v), dp))
    return round(gap, dp + 1) <= (10 ** -dp if s.source in ROUNDED_LEVELS else 0)


def check(q: Quote, d: Data, section: str | None = None) -> Verdict | None:
    """The data's verdict on one quoted sentence, or None when no series in the report covers it.

    A claim about the past is tested against the data as they stood when the document was published. When newer
    data have come out since, the verdict says what they show as well. A forecast is never marked right or wrong,
    and the part of a sentence before its forecast is tested on its own.
    """
    if section == "budget":
        return None
    found = subject(q.text, d, section)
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
    testable = said.strip() and not (forecast and forecast.start() < end) and not TREND.search(q.text)
    result = _test(said, then, mode, d) if testable else None
    # A figure stated anywhere before a forecast still counts, such as 'leave the cash rate target unchanged at 4.85'.
    if result is None and not forecast and not TREND.search(q.text):
        result = _test(q.text[end:], then, mode, d) if figures(q.text[end:]) else None

    parts = [story.sentence(reading(then))]
    if newer:
        parts.append(story.sentence(f"since then, {reading(s)}"))
    if forecast:
        parts.append("The forecast in this sentence can be tested when the period it covers is published.")
    stated = figures(q.text[end:])
    if (result == "consistent" and s.source in ROUNDED_LEVELS and stated
            and not any(round(abs(then.last), dp) == round(abs(v), dp) for v, dp in stated)):
        parts.append(f"The change calculated from the index levels in the {d.publisher(s.source)}'s "
                     f"{d.title(s.source).split(':')[0]}, which are "
                     "published to one decimal place, differs from the release's figure by 0.1 percentage points.")
    text = " ".join(parts) + cause
    if result:
        return Verdict(result, text, s.key)
    return Verdict("forecast" if forecast else "context", text, s.key)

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
from .data import Data, Series, freq, shift, target_band
from .quotes import Quote

# Indicator names as the documents write them, most specific first. "growth" series are read as a rate of growth,
# so "rose" means the value is above zero, and "slowed" or "picked up" means the rate went down or up. "level"
# series are read as a level, so "rose" means the value went up. "index" names a price or wage index whose series
# here is its year-ended growth: "the CPI rose 4.9%" says the index went up by that much, so it is read as a rate of
# growth when the figure is the latest value, and is not judged without one. Followed by "inflation" or "growth"
# ("CPI inflation", "WPI growth") the name is read as a level of that rate.
SUBJECTS: list[tuple[str, str, str]] = [
    (r"trimmed mean", "cpi_m_999902", "level"),
    (r"weighted median", "cpi_m_999903", "level"),
    (r"underlying inflation", "cpi_m_999902", "level"),
    (r"\bcpi\b|consumer price index", "cpi_m_10001", "index"),
    (r"headline inflation|inflation", "cpi_m_10001", "level"),
    (r"unemployment rate", "unemployment_rate", "level"),
    (r"employment[- ]to[- ]population", "employment_to_population", "level"),
    (r"participation rate", "participation_rate", "level"),
    (r"real wage", "real_wpi", "growth"),
    (r"wage price index|\bwpi\b", "wpi", "index"),
    (r"wages|labour costs", "wpi", "level"),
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

# Sources whose changes are calculated here from rounded index levels, so a change can differ from the one the
# publisher's release states. How far it can differ is worked out from the places the levels are published to.
ROUNDED_LEVELS = {"rba_commodity_prices"}
# How a change series calculated from index levels is named after its levels, and how many periods it spans.
LEVELS_OF = re.compile(r"icp_([my])_(.+)")
LAGS = {"m": 1, "y": 12}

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
# Words for a change in the pace of growth, read against the change in a growth rate rather than its sign.
FASTER = re.compile(r"\b(accelerated|accelerating|picked up|picking up|quickened|faster)\b", re.I)
SLOWER = re.compile(r"\b(slowed|slowing|slower|eased|easing|moderated|moderating)\b", re.I)
ELEVATED = re.compile(r"\b(elevated|too high|above (the )?(levels consistent with the )?(inflation )?target)\b", re.I)
# A claim about where inflation sits against the target band, read once any range of figures has been taken out.
BAND = re.compile(r"\b(within|inside|above|below)\s+(?:the\s+)?(?:(?:rba's|bank's|inflation|medium-term)\s+)*"
                  r"target\b", re.I)
BAND_WORD = {"within": "within", "inside": "within", "above": "above", "below": "below"}
BALANCE_KIND = re.compile(r"\b(deficit|surplus)\b", re.I)
_NUM = r"\d+(?:\.\d+)?\s*[¼½¾]?"
_UNIT = r"\s*(?:%|per\s*cent)"
# A year ("over 2025 to 2.6 per cent") is never the first number of a range.
_NOT_YEAR = r"(?!(?:19|20)\d{2}\b)"
# A range such as '2–3 per cent' or 'between 2 and 3 per cent', and a figure that names a target ('the 2.5 per cent
# target'), are not statements of where an indicator is. 'from 4.3 to 4.9 per cent' and 'by 0.1 to 4.9 per cent'
# are a change, not a range.
RANGE = re.compile(rf"(?:\bbetween\s+{_NUM}(?:{_UNIT})?\s+and\s+{_NUM}{_UNIT}"
                   rf"|(?<![\d.]){_NUM}(?:{_UNIT})?\s*(?:–|—|-)\s*{_NUM}{_UNIT}"
                   rf"|(?<!from )(?<!by )(?<![\d.–—\-]){_NOT_YEAR}{_NUM}(?:{_UNIT})?\s+to\s+{_NUM}{_UNIT}"
                   rf"|(?<![\d.]){_NUM}{_UNIT}(?=\s+(?:inflation\s+)?target\b))", re.I)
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
    if mode == "index" and re.match(r"\s*(?:\([^)]*\)\s*)?(?:inflation|growth)\b", low[end:]):
        mode = "level"
    return d.series[key], mode, end


def predicate(text: str, start: int) -> str:
    """What the sentence says about its subject: the words after the subject's name, up to the end of the clause."""
    rest = text[start:]
    cut = re.search(r",|;|\band\b|\bbut\b|\bwhile\b|\bwhich\b", rest)
    return rest[: cut.start()] if cut else rest


def without_ranges(text: str) -> str:
    """The text with ranges of figures, such as the '2–3 per cent' of a target band, and figures that name a target
    taken out."""
    def cut(m: re.Match) -> str:
        # "rose 0.1 to 4.9 per cent" is a move and a level, not a range.
        before = text[: m.start()].split()
        return m.group(0) if before and before[-1].lower() in MOVE_WORDS else " "
    return re.sub(r"\s{2,}", " ", RANGE.sub(cut, text))


# Words after which "X to Y per cent" is a move of X to a level of Y.
MOVE_WORDS = {"rose", "fell", "increased", "decreased", "grew", "declined", "eased", "edged", "up", "down", "climbed",
              "dropped", "lifted", "lowered", "raised", "cut", "from", "by"}


def figures(text: str) -> list[tuple[float, int]]:
    """Per cent figures a sentence states as a value, with the decimal places they are written to. 5¼ per cent is
    (5.25, 2). The ends of a range and a figure that names a target are not stated values."""
    out = []
    for m in FIGURE.finditer(without_ranges(text)):
        v = float(m.group(1))
        dp = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
        if m.group(2):
            v += FRACTION[m.group(2)]
            dp = 2
        out.append((v, dp))
    return out


def band_claim(text: str) -> str | None:
    """'above', 'below' or 'within' when the text says where inflation sits against the target, else None."""
    plain = without_ranges(text)
    m = BAND.search(plain)
    if m:
        return BAND_WORD[m.group(1).lower()]
    return "above" if ELEVATED.search(plain) else None


def release_of(s: Series, d: Data):
    """The ABS release page for the series' source, or None."""
    release = d.registry[s.source].get("release") if s.source in d.registry else None
    return d.releases.get(release) if release else None


def latest_text(s: Series, mode: str) -> str:
    if mode == "growth":
        return f"{story.mid(s.name)} {_growth_words(s, s.latest)}"
    if mode == "balance":
        return f"{story.mid(s.name)} was {story.balance(s.last)} in {story.period(s.latest)}"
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


def as_at(s: Series, d: Data, date: str | None) -> tuple[Series, str]:
    """The series as it stood when a document was published, and how that is known:

    'latest' when every value had been published by the document's date (or the document gives no date, or the
    series has no release page to date it by); 'then' when values published after the document have been dropped;
    'unknown' when the data cannot show which values were out, and the whole series is returned only to be shown.

    The time from the end of a period to its release is read from the release page, and is used only when the page
    is for the series' latest period. When the page and the series are on different periods (one of them has not yet
    been updated) or the page gives no date, which values were out cannot be confirmed."""
    r = release_of(s, d)
    if r is None:
        return s, "latest"
    if not date:
        # An undated document is judged on the latest data, unless the data are behind their own release page.
        try:
            behind = freq(r.period) == freq(s.latest) and period_end(s.latest) < period_end(r.period)
        except ValueError:
            behind = False
        return s, ("unknown" if behind else "latest")
    if not r.release_date:
        return s, "unknown"
    try:
        page_end, data_end = period_end(r.period), period_end(s.latest)
    except ValueError:
        return s, "unknown"
    if r.release_date <= date:
        # The page's period was out by the date, and every earlier period with it.
        # Data behind the page (their read failed or is yet to update) may lack what the document spoke of.
        same = freq(r.period) == freq(s.latest)
        return (s, "latest") if (data_end == page_end if same else data_end <= page_end) else (s, "unknown")
    if data_end != page_end or not s.previous:
        return s, "unknown"
    lag = dt.date.fromisoformat(r.release_date) - data_end
    cutoff = dt.date.fromisoformat(date)
    kept = {p: v for p, v in s.values.items() if period_end(p) + lag <= cutoff}
    return (dataclasses.replace(s, values=kept), "then") if len(kept) >= 2 else (s, "unknown")


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


def _named_balance(text: str) -> str | None:
    """'deficit' or 'surplus' when the claim names one before its verb, as in 'the deficit increased'."""
    kind = BALANCE_KIND.search(text)
    verbs = [m.start() for m in (UP.search(text), DOWN.search(text), FLAT.search(text)) if m]
    return kind.group(1).lower() if kind and (not verbs or kind.start() < min(verbs)) else None


def _claim(claim_text: str, s: Series, mode: str) -> tuple[int | None, int | None]:
    """The direction the claim states and the direction the data show, each +1, -1, 0 or None."""
    claimed = claimed_direction(claim_text)
    move = story.direction(s, s.previous, s.latest) if s.previous else None
    if mode == "growth":
        faster, slower = bool(FASTER.search(claim_text)), bool(SLOWER.search(claim_text))
        if faster or slower:
            # 'slowed' and 'picked up' speak of the pace of growth: whether the rate itself went down or up.
            return (None if faster == slower else (1 if faster else -1)), move
        return claimed, _sign(s.last)
    if mode == "index":
        return claimed, _sign(s.last)
    if mode == "balance" and move is not None:
        named = _named_balance(claim_text)
        if named:
            # 'The deficit increased' speaks of the size of the deficit: the balance went down.
            return claimed, move * (1 if named == "surplus" else -1)
        if SIZE.search(claim_text):
            return claimed, move * (1 if s.last > 0 else -1)
    return claimed, move


def _test(claim_text: str, s: Series, mode: str, d: Data) -> str | None:
    """'consistent', 'inconsistent' or None for a claim about a series as it stood. Every part of the claim the data
    can test must hold for it to be consistent."""
    if mode == "context":
        return None
    held: list[bool] = []
    where = band_claim(claim_text) if s.key.startswith("cpi_m_") else None
    actual_where = story.against_band(s.last, target_band(d)) if where else None
    if where and actual_where:
        held.append(where == actual_where)
    claimed, actual = _claim(claim_text, s, mode)
    stated = figures(claim_text)
    if stated and mode != "balance":
        # A figure must be the latest value. One that isn't measures something else, such as a monthly change
        # beside an annual series, so the sentence's direction is not judged.
        if any(_near(s, v, dp, d) for v, dp in stated):
            held.append(claimed is None or actual is None or claimed == actual)
    elif mode != "index" and claimed is not None and actual is not None:
        # An index's direction is judged only beside its latest figure: without one, the period it moved over is
        # not known.
        held.append(claimed == actual)
    if not held:
        return None
    return "consistent" if all(held) else "inconsistent"


def level_bounds(s: Series, d: Data, p: str) -> tuple[float, float, int] | None:
    """For a change calculated from published index levels, the lowest and highest change the unrounded levels
    could give (each level within half a unit in its last published place), and the places the levels are
    published to. None when the series is not such a change or its levels are missing."""
    m = LEVELS_OF.fullmatch(s.key)
    levels = d.series.get(f"icp_{m.group(2)}") if m and s.source in ROUNDED_LEVELS else None
    if levels is None:
        return None
    before = shift(p, -LAGS[m.group(1)])
    if before not in levels.values or p not in levels.values:
        return None
    a, b, h = levels.values[before], levels.values[p], 0.5 * 10 ** -levels.decimals
    if a - h <= 0:
        return None
    return ((b - h) / (a + h) - 1) * 100, ((b + h) / (a - h) - 1) * 100, levels.decimals


def _near(s: Series, v: float, dp: int, d: Data) -> bool:
    """A stated figure is the latest value at the places it is written to. For a change calculated from rounded index
    levels, it may be any figure that, at the places it is written to, could round from a change the unrounded
    levels allow."""
    if round(abs(s.last), dp) == round(abs(v), dp):
        return True
    bounds = level_bounds(s, d, s.latest)
    if bounds is None:
        return False
    lo, hi, _ = bounds
    small, big = (0.0 if lo <= 0 <= hi else min(abs(lo), abs(hi))), max(abs(lo), abs(hi))
    half = 0.5 * 10 ** -dp
    return abs(v) - half <= big and abs(v) + half >= small


def as_calculated(s: Series, d: Data) -> Series:
    """The series with the changes calculated from the published index levels in place of the figures the RBA's
    release states, so that the release's own sentences are tested against the levels and not against themselves."""
    swapped = {p: d.calculated[(s.key, p)] for p in s.values if (s.key, p) in d.calculated}
    if not swapped:
        return s
    return dataclasses.replace(s, values={p: swapped.get(p, v) for p, v in s.values.items()})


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
    shown_series, mode, end = found
    # Judged on the changes calculated from the published levels; shown as the page shows them.
    s = as_calculated(shown_series, d)
    then, known = as_at(s, d, q.date)
    shown_then, _ = as_at(shown_series, d, q.date)
    # An ABS release can only be judged against data for the period it reports. When the release page and the Data
    # API are on different releases (a release hour, or one of them failed to update), the claim is shown, not judged.
    other_period = bool(q.period and freq(q.period) == freq(s.latest) and q.period != s.latest)
    judged = known != "unknown" and not other_period
    cause = " The data show the change, not what caused it." if CAUSE.search(q.text) else ""
    band = target_band(d)

    def reading(x: Series) -> str:
        text = latest_text(x, mode)
        if x.key.startswith("cpi_m_") and band and band_claim(q.text):
            text += f", {story.against_band(x.last, band)} the {story.band_text(band)} target band"
        return text

    forecast = FORECAST.search(q.text)
    said = predicate(q.text, end)
    if forecast and forecast.start() >= end:
        said = said[: max(0, forecast.start() - end)]
    testable = (judged and said.strip() and not (forecast and forecast.start() < end)
                and not TREND.search(q.text))
    result = _test(said, then, mode, d) if testable else None
    # A figure stated anywhere before a forecast still counts, such as 'leave the cash rate target unchanged at 4.85'.
    if result is None and judged and not forecast and not TREND.search(q.text):
        result = _test(q.text[end:], then, mode, d) if figures(q.text[end:]) else None

    parts = [story.sentence(reading(shown_then))]
    if known == "then":
        parts.append(story.sentence(f"since then, {reading(shown_series)}"))
    if other_period:
        parts.append(f"The release quoted reports {story.period(q.period)}, and the data read here run to "
                     f"{story.period(s.latest)}, so the sentence is not judged against them.")
    elif known == "unknown":
        parts.append("Which of these data had been published when this was said could not be confirmed, so the "
                     "sentence is not judged against them.")
    if forecast:
        parts.append("The forecast in this sentence can be tested when the period it covers is published.")
    parts += _rounding_note(result, q.text[end:], then, d)
    text = " ".join(parts) + cause
    if result:
        return Verdict(result, text, s.key)
    return Verdict("forecast" if forecast else "context", text, s.key)


def _rounding_note(result: str | None, text: str, s: Series, d: Data) -> list[str]:
    """When a release's figure matches only within the rounding of the published index levels, what the levels give
    and how far that is from the release's figure."""
    stated = figures(text)
    bounds = level_bounds(s, d, s.latest)
    if result != "consistent" or not stated or bounds is None:
        return []
    if any(round(abs(s.last), dp) == round(abs(v), dp) for v, dp in stated):
        return []
    v, dp = min(stated, key=lambda x: abs(abs(x[0]) - abs(s.last)))
    calc = round(abs(s.last), dp)
    gap = round(abs(calc - abs(v)), dp)
    places = bounds[2]
    return [f"The change calculated from the index levels in the {d.publisher(s.source)}'s "
            f"{d.title(s.source).split(':')[0]}, which are published to {story.count_word(places)} decimal "
            f"place{'' if places == 1 else 's'}, is {story.pct(calc, dp)}, {story.num(gap, dp)} percentage "
            f"point{'' if gap == 1 else 's'} from the release's figure."]

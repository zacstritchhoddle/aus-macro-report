"""Plain-language sentences generated from the data.

Each section of the report opens with what changed in the latest release: which way and by how much, before the
level and the longer view. Every number, period and judgement word is computed here from the series themselves,
so the words change when the data do.
"""
from __future__ import annotations

import datetime as dt
import re

from .data import Series, freq, shift
from .fmt import MONTH, MINUS

# A move is small when it is no bigger than the 25th percentile of the series' own earlier moves, and large when it
# is bigger than the 90th. The cut points are read from each series' history, so they change as the data do.
SMALL_SHARE, LARGE_SHARE = 0.25, 0.9


# ------------------------------------------------------------------ numbers and periods

def num(v: float, dp: int = 1) -> str:
    s = f"{abs(v):,.{dp}f}"
    return (MINUS if v < 0 and float(s.replace(",", "")) != 0 else "") + s


def pct(v: float, dp: int = 1) -> str:
    return num(v, dp) + "%"


def money(v_millions: float) -> str:
    """Millions of dollars as $x.x billion (or $x million under a billion), with no sign. The choice between millions
    and billions is made on the value as it would be printed in millions, so 999.6 is $1.0 billion, not $1,000
    million."""
    v = abs(v_millions)
    return f"${v / 1000:,.1f} billion" if round(v) >= 1000 else f"${v:,.0f} million"


def balance(v_millions: float) -> str:
    """A balance as it reads in a sentence: 'a surplus of $1.5 billion', 'a deficit of $37.7 billion', or 'balanced'
    when it rounds to zero at the precision the report shows money."""
    if money(v_millions) == money(0):
        return "balanced"
    return f"a {'surplus' if v_millions > 0 else 'deficit'} of {money(v_millions)}"


def people(v: float) -> str:
    v = abs(v)
    if v >= 1e6:
        return f"{v / 1e6:.2f} million"
    return f"{round(v, -2):,.0f}"


def value(s: Series, v: float) -> str:
    if s.unit == "%":
        return pct(v, s.decimals)
    if s.unit == "$m":
        return money(v)
    if s.unit == "persons":
        return people(v)
    if s.unit == "rate":
        return f"US${v:.2f}"
    return num(v, s.decimals)


def period(p: str, year: bool = True) -> str:
    """2026-10 is October 2026, 2026-Q3 the September quarter 2026, 2026-12-17 is 17 December 2026."""
    if "-Q" in p:
        y, q = p.split("-Q")
        return f"the {MONTH[int(q) * 3 - 1]} quarter" + (f" {y}" if year else "")
    if len(p) == 7:
        return MONTH[int(p[5:]) - 1] + (f" {p[:4]}" if year else "")
    d = dt.date.fromisoformat(p)
    return f"{d.day} {MONTH[d.month - 1]}" + (f" {d.year}" if year else "")


def day(d: str, year: bool = True) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.day} {MONTH[x.month - 1]}" + (f" {x.year}" if year else "")


def weekday(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x:%A} {x.day} {MONTH[x.month - 1]} {x.year}"


def pair(a: str, b: str) -> tuple[str, str]:
    """Labels for two periods, naming the year once when both fall in the same year."""
    same = a[:4] == b[:4]
    return period(a, year=not same), period(b)


def count_word(n: int) -> str:
    words = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
    return words[n] if 0 <= n < len(words) else str(n)


def times(n: int) -> str:
    return {1: "once", 2: "twice"}.get(n, f"{count_word(n)} times")


# ------------------------------------------------------------------ names in a sentence

_KEEP = {"Australia", "Australian", "US", "A$", "US$"}
_THE = {"rate", "ratio", "target", "account", "index", "mean", "median", "trade", "goods", "dollar", "loans"}


def mid(name: str) -> str:
    """A publisher's label as it reads mid sentence: 'Trimmed Mean' is 'the trimmed mean', 'Unemployment rate' is
    'the unemployment rate', and acronyms and proper names keep their capitals."""
    if len(name.split()) >= 3 and name == name.title():
        # A proper name such as 'Wage Price Index' keeps its capitals; 'Real Wage Price Index' reads 'the real ...'.
        text = name[0].lower() + name[1:] if name.startswith("Real ") else name
        return f"the {text}"
    words = []
    for w in name.split():
        core = w.strip("(),")
        keep = core in _KEEP or (len(core) > 1 and core.isupper()) or any(c.isdigit() for c in core)
        words.append(w if keep else w.lower())
    text = " ".join(words)
    last = re.sub(r"[^a-z]", "", words[-1].lower()) if words else ""
    return f"the {text}" if last in _THE and not text.startswith("the ") else text


def credit_name(s: Series) -> str:
    """A credit series named by what is borrowed, keeping the RBA's qualifier: 'Housing credit', 'Business credit
    (including select financial businesses)'."""
    head, _, rest = s.name.partition(" including ")
    return f"{head} credit" + (f" (including {rest})" if rest else "")


def mid_name(name: str) -> str:
    """A name mid sentence, keeping the capitals of a proper name it starts with: 'Wage Price Index deflated by the
    All groups CPI' reads 'the Wage Price Index deflated by the All groups CPI'."""
    m = re.match(r"(?:[A-Z][a-z]+ ){2,}[A-Z][a-z]+\b", name)
    return f"the {name}" if m and m.end() < len(name) and not name.startswith("The ") else mid(name)


def phrase(s: Series) -> str:
    """How a series reads as the subject of a sentence: 'annual CPI inflation', 'annual growth in the Wage Price
    Index', 'the unemployment rate'. A series of year-ended changes is named for its annual rate, not for the index
    the rate is calculated from."""
    name = mid_name(s.name)
    if s.key.startswith("cpi_"):
        core = s.name.removeprefix("All groups, ").removeprefix("All groups ").removesuffix(" component")
        core = core.removesuffix(", seasonally adjusted")
        return f"annual {core if core.isupper() or 'CPI' in core else core.lower()} inflation"
    if s.key.startswith("credit_"):
        return f"{s.basis.split(', ')[0]} in {mid(credit_name(s))}"
    if s.basis.startswith("year-ended % change"):
        return f"annual growth in {name}"
    if s.basis.startswith("quarterly % change"):
        return f"quarterly growth in {name}"
    if s.unit == "rate":
        return "the " + s.name.split(" in ")[0]
    return name


# ------------------------------------------------------------------ describing a change

def direction(s: Series, a: str, b: str) -> int:
    """+1, -1 or 0, judged at the precision the report shows the values."""
    x, y = s.rounded(s.values[a]), s.rounded(s.values[b])
    return (y > x) - (y < x)


def shown_move(s: Series, a: str, b: str) -> float:
    """The size of the move from a to b as the report shows it: the difference between the two values each rounded to
    the places they are printed to (for a series compared in per cent, the per cent change between the rounded
    values), itself rounded to the places a move is read to."""
    x, y = s.rounded(s.values[a]), s.rounded(s.values[b])
    if s.change == "pct":
        move = (y / x - 1) * 100 if x else s.diff(a, b)
        return round(abs(move), s.decimals + 1)
    return round(abs(y - x), s.decimals)


def percentile(ordered: list[float], share: float) -> float:
    """The value a share of the way through sorted values, between the two nearest when it falls between them."""
    at = share * (len(ordered) - 1)
    low = int(at)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (at - low) * (ordered[high] - ordered[low])


def size(s: Series, a: str, b: str) -> str:
    """'small', 'moderate' or 'large': where this move ranks among every earlier move in the same series, each
    measured between the values as the report shows them, so the word fits the figures printed beside it. Moves of
    zero are left out, so a series that is mostly unchanged, such as the cash rate, is measured against the moves it
    did make."""
    p = s.periods
    earlier = [shown_move(s, x, y) for x, y in zip(p, p[1:]) if y < b]
    earlier = [c for c in earlier if c]
    if len(earlier) < 8:
        return "moderate"
    earlier.sort()
    tiny = 1e-9  # the cut points are calculated in floating point
    small, large = percentile(earlier, SMALL_SHARE) + tiny, percentile(earlier, LARGE_SHARE) + tiny
    move = shown_move(s, a, b)
    return "small" if move <= small else ("large" if move > large else "moderate")


def verb(s: Series, a: str, b: str, up="rose", down="fell") -> str:
    d, z = direction(s, a, b), size(s, a, b)
    if d == 0:
        return "was unchanged"
    word = up if d > 0 else down
    if z == "small":
        return ("edged up" if d > 0 else "edged down") if up == "rose" else f"{word} slightly"
    return f"{word} sharply" if z == "large" else word


def moved(s: Series, a: str | None = None, b: str | None = None, name: str | None = None) -> str:
    """'The unemployment rate rose from 4.3% in October to 4.5% in November', or 'held at 4.3% in November'."""
    b = b or s.latest
    a = a or s.previous
    name = name or mid(s.name)
    la, lb = pair(a, b)
    if direction(s, a, b) == 0:
        return f"{name} held at {value(s, s.values[b])} in {lb}"
    return f"{name} {verb(s, a, b)} from {value(s, s.values[a])} in {la} to {value(s, s.values[b])} in {lb}"


def over_year(s: Series, b: str | None = None) -> str | None:
    """'up from 3.8% a year earlier', or None when the series has no value a year before."""
    b = b or s.latest
    a = shift(b, -1, years=True) if freq(b) != "D" else None
    if a not in s.values:
        return None
    d = direction(s, a, b)
    if d == 0:
        return "the same as a year earlier"
    return f"{'up' if d > 0 else 'down'} from {value(s, s.values[a])} a year earlier"


def highest_since(s: Series, b: str | None = None) -> str | None:
    """'the highest since March 2024' when the latest value is the highest or lowest in more than a year."""
    b = b or s.latest
    keys = [k for k in s.periods if k < b]
    v = s.rounded(s.values[b])
    for word, test in (("highest", lambda x: x >= v), ("lowest", lambda x: x <= v)):
        earlier = [k for k in keys if test(s.rounded(s.values[k]))]
        last = earlier[-1] if earlier else None
        n_back = len(keys) - (keys.index(last) + 1 if last else 0)
        if n_back >= (4 if freq(b) == "Q" else 12):
            if last:
                return f"the {word} since {period(last)}"
            return f"the {word} since at least {period(keys[0])}" if keys else None
    return None


def against_band(v: float, band: tuple[float, float] | None) -> str | None:
    if not band:
        return None
    lo, hi = band
    if v > hi:
        return "above"
    if v < lo:
        return "below"
    return "within"


def band_text(band: tuple[float, float]) -> str:
    return f"{num(band[0], 0) if band[0] == int(band[0]) else num(band[0])} to {num(band[1], 0) if band[1] == int(band[1]) else num(band[1])}%"


def standardised_change(s: Series) -> float:
    typical = s.typical_change()
    if not s.previous or typical == 0:
        return 0.0
    return s.diff(s.previous, s.latest) / typical


def sentence(*parts: str | None) -> str:
    """Joins clauses into one sentence, skipping empty ones, with a capital and a full stop."""
    text = ", ".join(p for p in parts if p)
    return (text[0].upper() + text[1:] + ("" if text.endswith(".") else ".")) if text else ""


def paragraph(*sentences: str | None) -> str:
    return " ".join(s for s in sentences if s)

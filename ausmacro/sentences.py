"""The report's main sentences and chart titles, in plain English.

Each function takes series and returns whole sentences, or a chart title, that hold for any value the series can take.
Directions are judged on the figures as printed, so a sentence never says 'rose from 4.9% to 4.9%', and two moves are
joined by 'but' only when they go opposite ways.
"""
from __future__ import annotations

from .data import Series
from .story import count_word, day, direction, money, num, pair, pct, people, period, value


def _sign(s: Series, v: float) -> int:
    """+1, -1 or 0 for a value as the report prints it."""
    r = s.rounded(v)
    return (r > 0) - (r < 0)


def _cap(text: str) -> str:
    return text[0].upper() + text[1:]


def _earlier(s: Series) -> str:
    """The previous period, naming its year only when it differs from the latest one's."""
    return pair(s.previous, s.latest)[0]


# ------------------------------------------------------------------ rates and percentage changes

def rate(name: str, s: Series, interval: tuple[float, float] | None = None, aside: str = "") -> str:
    """A rate beside the period before and a year earlier. interval is the publisher's own confidence interval for the
    latest change: a change it cannot tell from none is 'little changed', not a rise or a fall."""
    who = f"{name}, {aside}," if aside else name
    now, when, ago = value(s, s.last), period(s.latest), s.year_ago()
    then = value(s, s.values[ago]) if ago else ""
    over = direction(s, ago, s.latest) if ago else 0
    if not s.previous:
        return f"{who} was {now} in {when}."
    move, before = direction(s, s.previous, s.latest), value(s, s.values[s.previous])
    if move == 0:
        tail = "" if not ago else f", compared with {then} a year earlier" if over else ", the same as a year earlier"
        return f"{who} was unchanged at {now} in {when}{tail}."
    if interval and interval[0] <= 0 <= interval[1]:
        tail = "" if not ago else (f" and {'up' if over > 0 else 'down'} from {then} a year earlier" if over else
                                   " and the same as a year earlier")
        return f"{who} was {now} in {when}, little changed from {before} in {_earlier(s)}{tail}."
    text = f"{who} {'rose' if move > 0 else 'fell'} to {now} in {when}, from {before} in {_earlier(s)}"
    if not ago:
        return text + "."
    if over == move:
        return f"{text} and {then} a year earlier."
    # 'fell to 5.3%, from 5.6% in September and 5.1% a year earlier' would say it fell from 5.1%.
    return f"{text}. A year earlier it was {'' if over else 'also '}{then}."


def _moved(s: Series, v: float | None = None, up: str = "rose", down: str = "fell", flat: str = "were unchanged") -> str:
    """'rose 5.8%' for a series of percentage changes."""
    v = s.last if v is None else v
    k = _sign(s, v)
    return f"{up if k > 0 else down} {pct(abs(v), s.decimals)}" if k else flat


def _then(first: Series, second: Series, up: str = "rose", down: str = "fell", flat: str = "were unchanged") -> str:
    """The second of two moves, without its verb when it is the first one's."""
    k = _sign(second, second.last)
    return pct(abs(second.last), second.decimals) if k and k == _sign(first, first.last) else _moved(second, None, up, down, flat)


def _join(first: Series, second: Series) -> str:
    return "but" if _sign(first, first.last) * _sign(second, second.last) < 0 else "and"


def over_the_year(first: tuple[str, Series], second: tuple[str, Series]) -> str:
    (a, s), (b, t) = first, second
    return _cap(f"{a} {_moved(s)} over the year and {b} {_then(s, t)}.")


def quarter_and_year(name: str, q: Series, y: Series, down: str = "shrank", when: str | None = None) -> str:
    """The change in the quarter and over the year. The year is left out when it ends in another quarter. when stands in
    for the quarter's name after a sentence that has given it."""
    flat = "did not grow"
    text = f"{name} {_moved(q, None, 'grew', down, flat)} in {when or period(q.latest)}"
    if y.latest != q.latest:
        return text + "."
    k, j = _sign(q, q.last), _sign(y, y.last)
    if k == j == 0:
        return f"{text} or over the year."
    return f"{text} {'and' if k == j else 'but'} {_then(q, y, 'grew', down, flat)} over the year."


# ------------------------------------------------------------------ jobs and wages

def employment(change: dict, level: float, p: str) -> str:
    """The month's change in employment, and whether the ABS's confidence interval can tell it from no change."""
    # A figure that prints as zero is no change, so an interval that reaches it does not rule no change out.
    shown = lambda v: 0 if people(v) == people(0) else (1 if v > 0 else -1)
    way = lambda v: f"a {'rise' if shown(v) > 0 else 'fall'} of {people(v)}" if shown(v) else "no change"
    k = shown(change["change"])
    text = (f"Employment {'rose' if k > 0 else 'fell'} by an estimated {people(change['change'])}" if k else
            "Employment was unchanged") + f" in {period(p)}"
    span = f"95% range runs from {way(change['lower'])} to {way(change['upper'])}.".replace("95", f"{level * 100:.0f}", 1)
    if shown(change["lower"]) * shown(change["upper"]) > 0:
        return f"{text}. The ABS's {span}"
    return f"{text}, but the survey can't tell whether it really changed: the ABS's {span}"


def pay(wages: Series, prices: Series, real: Series) -> str:
    """Wages against prices over the same year, then what is left after inflation."""
    p = wages.latest
    text = f"Wages {_moved(wages)} over the year to {period(p)}"
    if p not in prices.values or p not in real.values:
        return text + "."
    return f"{text}, while prices {_moved(prices, prices.values[p])}. After inflation, wages {_moved(real, real.values[p])}."


# ------------------------------------------------------------------ trade and the dollar

def _side(v: float) -> int:
    """+1 for a surplus in $ million, -1 for a deficit, 0 for one that prints as zero."""
    return 0 if round(v) == 0 else (1 if v > 0 else -1)


_SIDES = {1: "surplus", -1: "deficit"}


def _since(s: Series) -> str:
    """How a balance compares with the one before: ', down from $2.8 billion in September'."""
    if not s.previous:
        return ""
    before = s.values[s.previous]
    k, j = _side(s.last), _side(before)
    if j != k:
        return f", after a {_SIDES[j]} of {money(before)} in {_earlier(s)}" if j else f", after being in balance in {_earlier(s)}"
    if not k:
        return ""
    if money(before) == money(s.last):
        return f", the same as in {_earlier(s)}"
    return f", {'up' if abs(s.last) > abs(before) else 'down'} from {money(before)} in {_earlier(s)}"


def goods_trade(s: Series) -> str:
    k = _side(s.last)
    if not k:
        return f"Australia's goods exports and imports were equal in {period(s.latest)}{_since(s)}."
    return (f"Australia sold {money(s.last)} {'more' if k > 0 else 'less'} in goods than it bought from overseas in "
            f"{period(s.latest)}{_since(s)}.")


def current_account(s: Series) -> str:
    k = _side(s.last)
    if not k:
        return f"The current account was in balance in {period(s.latest)}{_since(s)}."
    return f"The current account {_SIDES[k]} was {money(s.last)} in {period(s.latest)}{_since(s)}."


def terms_of_trade(s: Series) -> str:
    now, when = value(s, s.last), period(s.latest)
    k = direction(s, s.previous, s.latest) if s.previous else None
    if k is None:
        return f"The terms of trade index, export prices relative to import prices, was {now} in {when}."
    if k == 0:
        return f"Export and import prices moved together: the terms of trade index was unchanged at {now} in {when}."
    return (f"Export prices {'rose' if k > 0 else 'fell'} relative to import prices: the terms of trade index was {now} "
            f"in {when}, {'up' if k > 0 else 'down'} from {value(s, s.values[s.previous])} in {_earlier(s)}.")


def dollar(daily: Series, monthly: Series) -> str:
    """The latest day's rate first: the last full month's average can be weeks old."""
    text = f"The Australian dollar was worth {value(daily, daily.last)} on {day(daily.latest)}."
    if not monthly.previous:
        return text
    k = direction(monthly, monthly.previous, monthly.latest)
    when = period(monthly.latest, year=monthly.latest[:4] != daily.latest[:4])
    before = f"{value(monthly, monthly.values[monthly.previous])} in {_earlier(monthly)}"
    return (f"{text} It averaged {value(monthly, monthly.last)} in {when}, "
            + (f"{'up' if k > 0 else 'down'} from {before}." if k else f"the same as in {_earlier(monthly)}."))


def dollar_overall(change: float, latest: str) -> str:
    """The RBA's trade-weighted index: the dollar against its trading partners' currencies, weighted by trade."""
    size = round(change, 1)
    said = f"{'rose' if size > 0 else 'fell'} {pct(abs(size))}" if size else "was unchanged"
    return (f"Against the currencies of Australia's main trading partners, the Australian dollar {said} over the year to "
            f"{day(latest)}.")


# ------------------------------------------------------------------ commodities

SDR = "SDR, a basket of five major currencies"  # the RBA's glossary: a weighted basket of five currencies


def commodity_prices(aud: Series, sdr: Series, note: str = "") -> str:
    """The month's change in both currencies the RBA reports: a move in one can be the exchange rate's doing."""
    other = _then(aud, sdr, flat="") if _sign(aud, aud.last) == _sign(sdr, sdr.last) else _moved(sdr)
    return (f"Commodity prices {_moved(aud)} in Australian dollars in {period(aud.latest)}{note}, {_join(aud, sdr)} "
            f"{other + ' ' if other else ''}in {SDR}.")


def commodity_prices_year(aud: Series, sdr: Series) -> str:
    return f"Over the year they {_moved(aud)} in Australian dollars {_join(aud, sdr)} {_then(aud, sdr)} in SDR."


def commodity_types(types: list[tuple[str, Series]]) -> str:
    """Each type's change in the month, from the largest rise to the largest fall."""
    parts = [f"{name} {_moved(s)}" for name, s in sorted(types, key=lambda t: -t[1].last)]
    return f"In SDR over the month, {', '.join(parts[:-1])}{' and ' if parts[1:] else ''}{parts[-1]}."


def largest_export(s: Series) -> str:
    text = f"{s.name} earned {money(s.last)} in {period(s.latest)}, more than any other commodity group"
    ago = s.year_ago()
    if not ago:
        return text + "."
    change = round(s.diff(ago, s.latest), 1)
    than = f"{pct(abs(change))} {'more' if change > 0 else 'less'} than" if change else "about the same as"
    return f"{text} and {than} a year earlier."


# ------------------------------------------------------------------ interest rates and borrowing

def decision(changes: list[list], decided: str | None) -> str:
    """The Board's latest decision. changes holds [day it took effect, change, new level]."""
    effective, change, level = changes[-1]
    act = "kept the cash rate target at" if not change else f"{'raised' if change > 0 else 'cut'} the cash rate target to"
    when = f"on {day(decided)}" if decided else f"at its latest decision, in effect from {day(effective)}"
    return f"The RBA {act} {pct(level, 2)} {when}."


def year_so_far(changes: list[list], decided: str | None) -> str | None:
    """The changes in the year of the latest decision, or the last change when that year has had none."""
    year = (decided or changes[-1][0])[:4]
    first = next(i for i, c in enumerate(changes) if c[0][:4] >= year)
    moves = [c[1] for c in changes[first:] if c[1]]
    if moves and first:
        count = lambda n, word: [f"{count_word(n)} {word}{'' if n == 1 else 's'}"] if n else []
        what = count(sum(m > 0 for m in moves), "rise") + count(sum(m < 0 for m in moves), "cut")
        return f"It started {year} at {pct(changes[first - 1][2], 2)} and has had {' and '.join(what)} since."
    past = [c for c in changes if c[1]]
    if not past:
        return None
    effective, change, _ = past[-1]
    return (f"The last change was a {'rise' if change > 0 else 'cut'} of {num(abs(change), 2)} percentage points, in "
            f"effect from {day(effective)}.")


def gap_to_inflation(target: float, underlying: Series) -> str:
    gap, when = round(target - underlying.last, 2), period(underlying.latest)
    if not gap:
        return f"The target is the same as underlying inflation in {when}."
    return (f"The target is {num(abs(gap), 2)} percentage points {'above' if gap > 0 else 'below'} underlying inflation, which "
            f"was {value(underlying, underlying.last)} in {when}.")


def debt(name: str, s: Series) -> str:
    """Growth in debt over the year. The pace before is compared as a pace, so slower growth never reads as a fall."""
    text = f"{name} {_moved(s, None, 'grew', 'shrank', 'did not grow')} over the year to {period(s.latest)}"
    k = _sign(s, s.last)
    if not s.previous or not k or _sign(s, s.values[s.previous]) != k:
        return text + "."
    before = pct(abs(s.values[s.previous]), s.decimals)
    if not direction(s, s.previous, s.latest):
        return f"{text}, the same pace as in {_earlier(s)}."
    faster = abs(s.last) > abs(s.values[s.previous])
    return f"{text}, {'up' if faster else 'down'} from {before} over the year to {_earlier(s)}."


def home_loans(total: Series, investors: Series, occupiers: Series) -> str:
    text = f"The value of new home loans {_moved(total, flat='was unchanged')} in {period(total.latest)}"
    if not investors.latest == occupiers.latest == total.latest:
        return text + "."
    return f"{text}: loans to investors {_moved(investors)} and to owner-occupiers {_then(investors, occupiers)}."


# ------------------------------------------------------------------ forecasts

def _short(v: float) -> str:
    """A forecast without trailing zeros: 5.25%, 3.5%, 5%."""
    return num(v, 2).rstrip("0").rstrip(".") + "%"


def rba_path(what: str, path: list[tuple[str, float]], who: str = "The RBA") -> str:
    """From the first quarter still to come to the last one forecast."""
    (p, a), (q, b) = path[0], path[-1]
    text = f"{who} forecasts {what} of {pct(a)} in {period(p)}"
    if q == p:
        return text + "."
    if a == b:
        return f"{text} and again in {period(q)}."
    return f"{text}, {'easing' if b < a else 'rising'} to {pct(b)} by {period(q)}."


def treasury_beside_rba(p: str, treasury: tuple[float, float], rba: tuple[float, float] | None) -> str:
    """Both bodies' inflation and unemployment forecasts for the one quarter both cover."""
    text = (f"For {period(p)}, Treasury forecasts inflation of {_short(treasury[0])} and unemployment of "
            f"{_short(treasury[1])}.")
    return f"{text} The RBA forecasts {_short(rba[0])} and {_short(rba[1])}." if rba else text


# ------------------------------------------------------------------ chart titles

def _run(periods: list[str], test) -> tuple[int, bool]:
    """How many of the latest periods in a row pass a test, and whether that is every period there is."""
    n = 0
    for p in reversed(periods):
        if not test(p):
            break
        n += 1
    return n, n == len(periods)


def _row(run: tuple[int, bool], unit: str) -> str:
    n, every = run
    return f"for {'at least ' if every else ''}{count_word(n)} {unit}s in a row"


def growth_title(s: Series) -> str:
    k = _sign(s, s.last)
    run = _run(s.periods, lambda p: _sign(s, s.values[p]) == k)
    if not k or run[0] < 2:
        return f"The economy {'grew' if k > 0 else 'shrank' if k else 'did not grow'} in {period(s.latest)}"
    return f"The economy has {'grown' if k > 0 else 'shrunk'} {_row(run, 'quarter')}"


def wages_title(wages: Series, prices: Series) -> str:
    def gap(p: str) -> int:
        a, b = wages.rounded(wages.values[p]), prices.rounded(prices.values[p])
        return (a > b) - (a < b)

    shared = [p for p in wages.periods if p in prices.values]
    k = gap(shared[-1])
    run = _run(shared, lambda p: gap(p) == k)
    if not k or run[0] < 2:
        where = {1: "was above", -1: "was below", 0: "matched"}[k]
        return f"Wage growth {where} inflation in {period(shared[-1])}"
    return f"Wage growth has been {'above' if k > 0 else 'below'} inflation {_row(run, 'quarter')}"


def trade_title(s: Series) -> str:
    k = _side(s.last)
    run = _run(s.periods, lambda p: _side(s.values[p]) == k)
    state = f"in {_SIDES.get(k, 'balance')}"
    if not k or run[0] < 2:
        return f"Goods trade was {state} in {period(s.latest)}"
    return f"Goods trade has been {state} {_row(run, 'month')}"


def year_ago_title(subject: str, s: Series) -> str | None:
    """'Unemployment is higher than a year ago', or None without a value a year before."""
    ago = s.year_ago()
    if not ago:
        return None
    k = direction(s, ago, s.latest)
    return f"{subject} {'higher than' if k > 0 else 'lower than' if k else 'the same as'} a year ago"


def pace_title(first: tuple[str, Series], second: tuple[str, Series], otherwise: str) -> str:
    """Which of two is growing faster. A plain title when either is not growing."""
    (a, s), (b, t) = first, second
    if min(_sign(s, s.last), _sign(t, t.last)) < 1:
        return otherwise
    x, y = s.rounded(s.last), t.rounded(t.last)
    return f"{a} is growing {'faster than' if x > y else 'more slowly than' if x < y else 'as fast as'} {b}"


def cash_rate_title(s: Series) -> str:
    text, ago = f"The cash rate target is {value(s, s.last)}", s.year_ago()
    if not ago:
        return text
    k = direction(s, ago, s.latest)
    return f"{text}, " + (f"{'up' if k > 0 else 'down'} from {value(s, s.values[ago])} a year ago" if k else
                          "the same as a year ago")

"""Pure calculations on official values. No input or output, so every function is easy to test."""
from __future__ import annotations

import datetime as dt


def real_growth(nominal_pct: float, prices_pct: float) -> float:
    """Growth after prices, in %, from two annual growth rates: (1+n)/(1+p) - 1."""
    return ((1 + nominal_pct / 100) / (1 + prices_pct / 100) - 1) * 100


def implied_growth_of_divisor(total_pct: float, per_unit_pct: float) -> float:
    """Growth in the divisor implied by growth in a total and in the total per unit, such as population from GDP and GDP per person."""
    return ((1 + total_pct / 100) / (1 + per_unit_pct / 100) - 1) * 100


def trailing_run(values: list[float], test) -> int:
    """How many of the latest values in a row pass test(previous, current)."""
    n = 0
    for prev, cur in zip(reversed(values[:-1]), reversed(values)):
        if test(prev, cur):
            n += 1
        else:
            break
    return n


def trailing_count(values: list[float], test) -> int:
    """How many of the latest values in a row pass test(value)."""
    n = 0
    for v in reversed(values):
        if test(v):
            n += 1
        else:
            break
    return n


def last_period_at_or_above(series: dict[str, float], level: float, before: str) -> str | None:
    hits = [p for p, v in series.items() if p < before and v >= level]
    return hits[-1] if hits else None


def month_end(month: str) -> dt.date:
    y, m = map(int, month.split("-"))
    return dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)


def step_series(changes: list[tuple[str, float]], months: list[str]) -> dict[str, float]:
    """Level in force at each month end, from (effective date, new level) pairs."""
    out = {}
    for m in months:
        end = month_end(m).isoformat()
        in_force = [lvl for d, lvl in sorted(changes) if d <= end]
        if in_force:
            out[m] = in_force[-1]
    return out


def changes_in_year(rows: list[tuple[str, float, float]], year: int, direction: int) -> int:
    """Number of moves in a year in one direction (+1 rises, -1 cuts) from (date, change, level) rows."""
    return sum(1 for d, chg, _ in rows if d.startswith(str(year)) and chg * direction > 0)


def level_before(rows: list[tuple[str, float, float]], date: str) -> float:
    return [lvl for d, _, lvl in sorted(rows) if d < date][-1]

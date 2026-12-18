"""Number and date formatting shared by the writer and charts."""
from __future__ import annotations

import datetime as dt
import html

MINUS = "−"
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
         "October", "November", "December"]


def f1(x: float) -> str:
    s = f"{abs(x):.1f}"
    return (MINUS if x < 0 and s != "0.0" else "") + s


def fsign(x: float) -> str:
    return (MINUS if x < 0 else "+") + f"{abs(x):.1f}"


def mlabel(m: str) -> str:
    y, mm = m.split("-")
    return f"{MON[int(mm) - 1]} {y}"


def qlabel(q: str) -> str:
    y, n = q.split("-Q")
    return f"{MON[int(n) * 3 - 1]} {y}"


def qlong(q: str) -> str:
    y, n = q.split("-Q")
    return f"the {MONTH[int(n) * 3 - 1]} quarter of {y}"


def period_full(k: str) -> str:
    return qlabel(k) + " quarter" if "-Q" in k else mlabel(k)


def day(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x:%A} {x.day} {x:%B %Y}"


def esc(s) -> str:
    return html.escape(str(s), quote=True)


WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def words(n: int) -> str:
    """Small whole numbers in words, as the style guide asks."""
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)

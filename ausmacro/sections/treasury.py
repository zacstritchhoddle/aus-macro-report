"""Treasury's view: MYEFO 2026-27 forecasts against the May Budget, the budget balance and debt, and
MYEFO sentences to check against the data."""
from __future__ import annotations

from .. import series
from ..sources.abs_release import number
from ._kit import Kit, fdec, fraction

ROWS = [("Real GDP, year-average growth", "real_gdp"), ("CPI, through the year to the June quarter", "cpi"),
        ("Wage Price Index, through the year to the June quarter, seasonally adjusted", "wpi"), ("Unemployment rate, June quarter, seasonally adjusted", "unemployment_rate")]
YEARS = ["2026_27", "2027_28"]


def load() -> dict:
    m, _ = series.facts("treasury_myefo")
    b, _ = series.facts("treasury_budget_bp1")
    quotes_raw, _ = series.text("treasury_myefo", "quotes.txt")
    lines = [l for l in quotes_raw.splitlines() if l.strip()]
    quotes = [(lines[i], lines[i + 1].removeprefix("url=")) for i in range(0, len(lines), 2)]
    fc = {(key, y, src): fraction(d[f"{src}_{key}_{y}"]) for key in [r[1] for r in ROWS] for y in YEARS
          for src, d in (("myefo", m), ("budget", b))}
    n = lambda d, k: number(d[k])
    return dict(
        fc=fc, quotes=quotes,
        UCB_BN=n(m, "myefo_underlying_cash_balance_2026_27_bn"), UCB_PCT=n(m, "myefo_underlying_cash_balance_2026_27_pct_gdp"),
        UCB_BUDGET_BN=n(b, "budget_underlying_cash_balance_2026_27_bn"),
        NET_DEBT_BN=n(m, "myefo_net_debt_june_2027_bn"), NET_DEBT_PCT=n(m, "myefo_net_debt_june_2027_pct_gdp"),
        NET_DEBT_BUDGET_BN=n(b, "budget_net_debt_june_2027_bn"),
    )


def build(k: Kit, v: dict) -> str:
    fc = v["fc"]
    head = '<tr role="row"><th role="columnheader">MYEFO forecast, % (Budget)</th><th role="columnheader">2026-27</th><th role="columnheader">2027-28</th></tr>'
    body = "".join(
        f'<tr role="row"><td role="cell">{label}</td>' + "".join(
            f'<td role="cell"><span class="fnow">{fdec(fc[(key, y, "myefo")])}</span> <span class="fwas">(Budget {fdec(fc[(key, y, "budget")])})</span></td>'
            for y in YEARS) + "</tr>" for label, key in ROWS)
    C1 = ("Treasury, MYEFO 2026-27, " + k.title["treasury_myefo"], k.url["treasury_myefo"])
    C2 = ("Treasury, " + k.title["treasury_budget_bp1"], k.url["treasury_budget_bp1"])
    return f'''
    <section class="row"><div class="main">
    <div class="ftitle" id="t-myefo">MYEFO forecasts lower GDP growth, higher inflation and a higher unemployment rate than the May Budget</div>
    <div class="fsub">{k.G("myefo", "MYEFO")} forecasts, 11 December 2026. 2026-27 Budget forecasts (12 May 2026) in brackets</div>
    <table role="table" class="fc" aria-labelledby="t-myefo"><thead role="rowgroup">{head}</thead><tbody role="rowgroup">{body}</tbody></table>
    <p>Treasury expects an {k.G("underlying_cash_balance", "underlying cash")} deficit of ${abs(v["UCB_BN"])} billion ({abs(v["UCB_PCT"])}% of GDP) in 2026-27, smaller than the ${abs(v["UCB_BUDGET_BN"])} billion forecast in the May Budget. It expects {k.G("net_debt")} of ${v["NET_DEBT_BN"]} billion ({v["NET_DEBT_PCT"]}% of GDP) at June 2027.</p>
    </div>{k.cite(C1, C2)}</section>'''

"""How is Australia doing against the world? Goods trade, the current account, terms of trade, the dollar."""
from __future__ import annotations

from .. import series
from ..charts import line_chart, table, vbar_chart
from ..fmt import mlabel, qlabel
from ..sources.abs_release import number
from ..fmt import MINUS
from ._kit import Kit, bn, bn_short


def load() -> dict:
    itgs, _ = series.facts("abs_itgs_release")
    bop, _ = series.facts("abs_bop_release")
    na, _ = series.facts("abs_na_release")
    fx, _ = series.facts("rba_exchange_rates")
    goods, _ = series.csv_series("abs_itgs_api")
    ca, _ = series.csv_series("abs_bop_api")
    xru, _ = series.csv_series("bis_xru_m")
    aud = {m: 1 / x for m, x in xru.items()}  # BIS gives A$ per US$, the page shows US$ per A$
    n = lambda d, k: number(d[k])
    last_m, last_q = list(goods)[-1], list(ca)[-1]
    # the release headline must agree with the stored series
    assert goods[last_m] == n(itgs, "goods_balance"), "goods balance: release and API disagree"
    assert ca[last_q] == n(bop, "current_account_balance"), "current account: release and API disagree"
    assert round(goods[last_m] - goods[list(goods)[-2]]) == n(itgs, "goods_balance_change")
    return dict(
        goods=goods, ca=ca, aud=aud,
        AUD_M=round(aud[list(aud)[-1]], 2), AUD_M_PY=round(aud[list(aud)[-13]], 2), AUD_MONTH=list(aud)[-1],
        GOODS_BAL=goods[last_m], GOODS_BAL_PREV=goods[list(goods)[-2]], GOODS_BAL_BN=goods[last_m] / 1000,
        GOODS_BAL_PREV_BN=goods[list(goods)[-2]] / 1000,
        CA_BN=ca[last_q] / 1000, CA_PREV_BN=ca[list(ca)[-2]] / 1000,
        TOT_Q=n(na, "terms_of_trade_qtr_change"), TOT_Y=n(na, "terms_of_trade_tty_change"),
        AUD_USD=n(fx, "aud_usd_latest"), TWI=n(fx, "twi_latest"), FX_DATE=fx["aud_usd_latest_date"],
    )


def build(k: Kit, v: dict) -> str:
    goods_bn = {m: x / 1000 for m, x in v["goods"].items()}
    ca_bn = {q: x / 1000 for q, x in v["ca"].items()}
    v["goods_bn"], v["ca_bn"] = goods_bn, ca_bn
    gm = list(goods_bn)
    c9 = vbar_chart("c9", goods_bn, -4, 10, 2, "--c-ink", {"2024-01": "Jan 2024", "2025-01": "Jan 2025", "2026-01": "Jan 2026", gm[-1]: mlabel(gm[-1])},
                    {gm[0], gm[-1]}, fmt=bn_short)
    t9 = table(["Month", "Balance on goods, $ billion"], [(mlabel(m), f"{x:.1f}".replace("-", MINUS)) for m, x in goods_bn.items()])
    cq = list(ca_bn)
    c10 = vbar_chart("c10", ca_bn, -40, 0, 10, "--c-ink", {"2023-Q1": "Mar 2023", "2024-Q1": "Mar 2024", "2025-Q1": "Mar 2025", cq[-1]: qlabel(cq[-1])},
                     {cq[-1]}, fmt=bn_short)
    t10 = table(["Quarter", "Balance on current account, $ billion"], [(qlabel(q), f"{x:.1f}".replace("-", MINUS)) for q, x in ca_bn.items()])
    am = list(v["aud"])
    c11 = line_chart("c11", [{"name": "US$ per A$", "col": "--c-ink", "data": v["aud"]}], 0.6, 0.75, 0.05,
                     {"2024-01": "Jan 2024", "2025-01": "Jan 2025", "2026-01": "Jan 2026", am[-1]: mlabel(am[-1])},
                     fmt=lambda x: f"US${x:.3f}")
    t11 = table(["Month", "US$ per A$, monthly average (derived from BIS A$ per US$)"],
                [(mlabel(m), f"{x:.4f}") for m, x in v["aud"].items()])
    PUB = {"abs_itgs_api": "ABS Data API", "abs_bop_api": "ABS Data API", "bis_xru_m": "BIS data API"}
    C = lambda sid: (PUB.get(sid, sid.split("_")[0].upper()) + ", " + k.title[sid], k.url[sid])
    f9 = k.fig("c9", f"The balance on goods surplus narrowed to {bn(v['GOODS_BAL'])} in {mlabel(gm[-1]).replace('Oct', 'October')}",
               [k.V("a", "", "Balance on goods, seasonally adjusted, current prices, monthly, $ billion", c9, t9)],
               "ABS International Trade in Goods, October 2026, via the ABS Data API")
    f10 = k.fig("c10", f"The current account deficit widened to {bn(abs(v['CA_BN']) * 1000)} in the September quarter 2026",
                [k.V("a", "", "Balance on current account, seasonally adjusted, current prices, quarterly, $ billion", c10, t10)],
                "ABS Balance of Payments, September quarter 2026, via the ABS Data API")
    f11 = k.fig("c11", f"The Australian dollar averaged US${v['AUD_M']:.2f} in {mlabel(am[-1]).replace('Nov', 'November')}, up from US${v['AUD_M_PY']:.2f} a year earlier",
                [k.V("a", "", "AUD/USD, US$ per A$, monthly average", c11, t11)],
                "Bank for International Settlements data API, exchange rates, Australian dollar")
    return f'''
    <section class="row"><div class="main">{f9}
    <p>The {k.G("trade_balance", "balance on goods")} fell from ${v["GOODS_BAL_PREV_BN"]:.1f} billion in September. The ABS says exports of metal ores fell and imports of fuel rose.</p>
    </div>{k.cite(C("abs_itgs_api"), C("abs_itgs_release"))}</section>
    <section class="row"><div class="main">{f10}
    <p>The {k.G("current_account")} deficit grew from ${abs(v["CA_PREV_BN"]):.1f} billion in the June quarter. Over the same quarter the {k.G("terms_of_trade")} rose {v["TOT_Q"]}%, and {v["TOT_Y"]}% over the year, so export prices rose faster than import prices. The deficit widened despite that gain, not because of it.</p>
    </div>{k.cite(C("abs_bop_api"), C("abs_bop_release"), C("abs_na_release"))}</section>
    <section class="row"><div class="main">{f11}
    <p>It has since fallen. On {v["FX_DATE"].replace("Dec", "December")} it bought US${v["AUD_USD"]:g}, and the {k.G("twi")} was {v["TWI"]}. A lower dollar raises the Australian dollar price of imports, so a lasting fall would tend to add to inflation.</p>
    </div>{k.cite(C("bis_xru_m"), C("rba_exchange_rates"), '<span class="der">Derived by code</span>: one divided by the BIS series in Australian dollars per US dollar')}</section>'''

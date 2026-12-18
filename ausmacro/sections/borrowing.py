"""Is borrowing getting cheaper or dearer? Lending rates, credit growth and new home lending."""
from __future__ import annotations

from .. import series
from ..charts import hbar_chart, table
from ..sources.abs_release import number
from ._kit import Kit


def load() -> dict:
    rates, _ = series.facts("rba_lending_rates")
    agg, _ = series.facts("rba_fin_agg")
    lend, _ = series.facts("abs_lending_release")
    n = lambda d, k: number(d[k])
    return dict(
        OO_RATE_OUT=n(rates, "owner_occupier_rate_outstanding"), OO_RATE_NEW=n(rates, "owner_occupier_rate_new"),
        HOUSING_CREDIT=n(agg, "housing_credit_12m"), HOUSING_CREDIT_PY=n(agg, "housing_credit_12m_prior_year"),
        BUSINESS_CREDIT=n(agg, "business_credit_12m"), BUSINESS_CREDIT_PY=n(agg, "business_credit_12m_prior_year"),
        TOTAL_CREDIT=n(agg, "total_credit_12m"), TOTAL_CREDIT_PY=n(agg, "total_credit_12m_prior_year"),
        NEW_LOANS_Q=n(lend, "dwelling_loan_commitments_value_qoq"), NEW_LOANS_BN=n(lend, "dwelling_loan_commitments_value"),
        NEW_LOANS_Y=n(lend, "dwelling_loan_commitments_value_yoy"), INVESTOR_LOANS_Q=n(lend, "investor_loan_commitments_value_qoq"),
    )


def build(k: Kit, v: dict) -> str:
    credit = [("Housing", v["HOUSING_CREDIT"]), ("Business", v["BUSINESS_CREDIT"]), ("Total", v["TOTAL_CREDIT"])]
    v["credit"] = credit
    c8 = hbar_chart("c8", credit, 0, 12, 2, "--c-ink")
    t8 = table(["Credit aggregate", "Year-ended growth to Oct 2026, %", "Year-ended growth to Oct 2025, %"],
               [("Housing", f"{v['HOUSING_CREDIT']}", f"{v['HOUSING_CREDIT_PY']}"),
                ("Business", f"{v['BUSINESS_CREDIT']}", f"{v['BUSINESS_CREDIT_PY']}"),
                ("Total", f"{v['TOTAL_CREDIT']}", f"{v['TOTAL_CREDIT_PY']}")])
    C_AGG = ("RBA, " + k.title["rba_fin_agg"], k.url["rba_fin_agg"])
    C_RATES = ("RBA, " + k.title["rba_lending_rates"], k.url["rba_lending_rates"])
    C_LEND = ("ABS, " + k.title["abs_lending_release"], k.url["abs_lending_release"])
    fig = k.fig("c8", f"Business credit grew {v['BUSINESS_CREDIT']}% over the year to October, faster than housing credit",
                [k.V("a", "", "Year-ended % change to October 2026, seasonally and break adjusted", c8, t8)],
                "RBA Financial Aggregates, October 2026, released 30 November 2026")
    return f'''
    <section class="row"><div class="main">{fig}
    <p>{k.G("housing_credit", "Housing credit")} grew {v["HOUSING_CREDIT"]}%, up from {v["HOUSING_CREDIT_PY"]}% a year earlier, and business credit {v["BUSINESS_CREDIT"]}%, up from {v["BUSINESS_CREDIT_PY"]}%, alongside the strong business investment shown under Activity. Loans already outstanding change slowly, so new lending is the earlier sign of how borrowers respond to higher rates.</p>
    <p>Owner-occupiers paid an average {v["OO_RATE_OUT"]:.2f}% a year on existing home loans in October 2026, before the 4 November rise, and {v["OO_RATE_NEW"]:.2f}% on new ones (variable and fixed loans together). The value of new home loans fell {abs(v["NEW_LOANS_Q"])}% in the September quarter to ${v["NEW_LOANS_BN"]} billion, and by {abs(v["INVESTOR_LOANS_Q"])}% for investors.</p>
    </div>{k.cite(C_AGG, C_RATES, C_LEND)}</section>'''

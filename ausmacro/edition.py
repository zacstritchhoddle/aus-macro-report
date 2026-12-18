"""Assembles one edition page from the archive, transforms, checks and charts.

The words here are the edition's writing. Every number in them comes from a stored official value
or a transform of one, never typed in by hand.
"""
from __future__ import annotations

import datetime as dt
import html
import re

from . import checks, glossary, registry, series, transforms
from .sections import borrowing, treasury, world
from .sections._kit import Kit, fdec
from .charts import hbar_chart, line_chart, table, vbar_chart
from .fmt import MON, MONTH, esc, f1, fsign, mlabel, qlabel, words
from .sources.abs_release import number

CITE_ASIDE = re.compile(r'<aside class="cite">(.*?)</aside>', re.S)
CITE_ITEM = re.compile(r'<details class="src">.*?</details>|<p>.*?</p>', re.S)

EDITION_DATE = "2026-12-16"


def load_values() -> dict:
    reg = registry.load()
    url = {k: s.url for k, s in reg.items()}

    cpi_monthly, _ = series.sdmx("abs_cpi_monthly_api")
    cpi_m = cpi_monthly["all"]
    cpi_q, _ = series.sdmx("abs_cpi_quarterly_api", by="INDEX")
    cpi_sa, tm, wm = cpi_q["999901"], cpi_q["999902"], cpi_q["999903"]
    lf, _ = series.sdmx("abs_lf_api", by="MEASURE")
    unemp, emppop, partic = lf["M13"], lf["M16"], lf["M12"]
    cpi_f, _ = series.facts("abs_cpi_release")
    lf_f, _ = series.facts("abs_lf_release")
    lfm_f, _ = series.facts("abs_lf_methodology")
    wpi_f, _ = series.facts("abs_wpi_release")
    na_f, _ = series.facts("abs_na_release")
    smp_f, _ = series.facts("rba_smp_2026_nov")
    cash_rows, _ = series.cash_rate()
    stmt, _ = series.statement()

    qnum = {"Mar": 1, "Jun": 2, "Sep": 3, "Dec": 4}
    wpi = dict(sorted((f"{k[-4:]}-Q{qnum[k[7:10]]}", float(v)) for k, v in wpi_f.items() if k.startswith("annual_")))
    return dict(reg=reg, url=url, cpi_m=cpi_m, cpi_sa=cpi_sa, tm=tm, wm=wm, unemp=unemp, emppop=emppop,
                partic=partic, cpi_f=cpi_f, lf_f=lf_f, lfm_f=lfm_f, wpi_f=wpi_f, na_f=na_f, smp_f=smp_f,
                cash_rows=cash_rows, stmt=stmt, wpi=wpi, calendar=registry.calendar())


def build() -> tuple[str, dict]:
    v = load_values()
    url, cpi_m, cpi_sa, tm, wm = v["url"], v["cpi_m"], v["cpi_sa"], v["tm"], v["wm"]
    unemp, emppop, partic, wpi = v["unemp"], v["emppop"], v["partic"], v["wpi"]
    cpi_f, lf_f, lfm_f, wpi_f, na_f, smp_f = v["cpi_f"], v["lf_f"], v["lfm_f"], v["wpi_f"], v["na_f"], v["smp_f"]
    cash_rows, stmt = v["cash_rows"], v["stmt"]

    CPI_REL, LF_REL, LF_METH = url["abs_cpi_release"], url["abs_lf_release"], url["abs_lf_methodology"]
    WPI_REL, NA_REL = url["abs_wpi_release"], url["abs_na_release"]
    API_CPI_M, API_CPI_Q, API_LF = url["abs_cpi_monthly_api"], url["abs_cpi_quarterly_api"], url["abs_lf_api"]
    RBA_MR, RBA_CASH, RBA_SMP = url["rba_statement"], url["rba_cash_rate"], url["rba_smp_2026_nov"]
    RBA_SCHED, RBA_BOARD = url["rba_schedules"], url["rba_board_schedule"]
    D_TARGET, D_TRIM, D_LFF = url["rba_target_explainer"], url["abs_underlying_inflation"], url["abs_lf_framework"]
    D_TS, D_RNNDI, D_NAG = url["abs_time_series_terms"], url["abs_real_income"], url["abs_na_glossary"]

    quarters = list(cpi_sa)
    months_lf = list(unemp)
    wpi_q = list(wpi)
    n = lambda d, k: number(d[k])
    CPI_OCT, CPI_SEP = n(cpi_f, "headline_annual"), n(cpi_f, "headline_annual_september")
    TM_OCT, WM_OCT, EXVOL_OCT = n(cpi_f, "trimmed_mean_annual"), n(cpi_f, "weighted_median_annual"), n(cpi_f, "excluding_volatile_annual")
    GOODS_OCT, SERV_OCT = n(cpi_f, "goods_annual"), n(cpi_f, "services_annual")
    FUEL_OCT, ELEC_OCT = n(cpi_f, "automotive_fuel_annual"), n(cpi_f, "electricity_annual")
    CAPITALS = {c.capitalize(): n(cpi_f, c) for c in ("sydney", "melbourne", "brisbane", "adelaide", "perth", "hobart", "darwin", "canberra")}
    EMP_CHG, EMP_LO, EMP_HI = int(n(lfm_f, "employment_change")), int(n(lfm_f, "employment_ci_low")), int(n(lfm_f, "employment_ci_high"))
    UR_CHG, UR_LO, UR_HI = n(lfm_f, "unemployment_rate_change"), n(lfm_f, "unemployment_rate_ci_low"), n(lfm_f, "unemployment_rate_ci_high")
    UR_TREND, UNDEREMP, UNDERUTIL = n(lf_f, "trend_unemployment_rate"), n(lf_f, "underemployment_rate"), n(lf_f, "underutilisation_rate")
    EMPLOYED, UNEMPLOYED, UNEMP_CHG = int(n(lf_f, "employed_persons")), int(n(lf_f, "unemployed_persons")), int(n(lf_f, "unemployed_change"))
    EMP_PCT_ABS, CI_LEVEL = n(lf_f, "employment_change_percent"), int(n(lfm_f, "confidence_level_percent"))
    TARGET_LO, TARGET_HI = 2, 3
    TRIM_EACH_END = 15  # ABS: about 15% of the weight is trimmed from each end
    TRIM_MIDDLE = 100 - 2 * TRIM_EACH_END
    WPI_SEP, AWARD = wpi[wpi_q[-1]], n(wpi_f, "award_increase_percent")
    GDP_Y, GDPPC_Y, RNNDIPC_Y = n(na_f, "gdp_through_year"), n(na_f, "gdp_per_capita_through_year"), n(na_f, "rnndi_per_capita_through_year")
    HOURS_Q, SAVING, SAVING_DEC25 = n(na_f, "hours_worked_quarter_change"), n(na_f, "household_saving_ratio_sep2026"), n(na_f, "household_saving_ratio_dec2025")
    BUS_INV_Q, BUS_INV_Y = n(na_f, "private_business_investment_quarter_change"), n(na_f, "private_business_investment_through_year")
    SMP_UR_DEC26, SMP_CPI_DEC27, SMP_TM_DEC27 = n(smp_f, "unemployment_dec2026"), n(smp_f, "cpi_dec2027"), n(smp_f, "trimmed_mean_dec2027")
    CASH_NOW = cash_rows[-1][2]
    assert checks.no_clear_change(EMP_LO, EMP_HI) and checks.no_clear_change(UR_LO, UR_HI)

    # derived, all through transforms
    real_wpi = {q: transforms.real_growth(wpi[q], cpi_sa[q]) for q in wpi_q}
    real_wpi_sep26 = real_wpi[wpi_q[-1]]
    neg_run = transforms.trailing_count([real_wpi[q] for q in wpi_q], lambda x: x < 0)
    pos = [q for q in wpi_q if real_wpi[q] > 0]
    first_pos, last_pos = pos[0], pos[-1]
    tm_rises = transforms.trailing_run([tm[q] for q in quarters], lambda a, b: b > a)
    tm_high_since = transforms.last_period_at_or_above(tm, tm[quarters[-1]], quarters[-1])
    pop_growth = transforms.implied_growth_of_divisor(GDP_Y, GDPPC_Y)
    ur_year_ago, ur_now = unemp["2025-10"], unemp[months_lf[-1]]
    ep_year_ago, ep_now = emppop["2025-10"], emppop[months_lf[-1]]
    real_cash = CASH_NOW - TM_OCT
    REAL_CASH = round(real_cash, 2)
    EMP_SEP = EMPLOYED - EMP_CHG  # September level implied by October level and the change
    EMP_SHARE = abs(EMP_CHG) / EMP_SEP * 100
    assert f"{EMP_SHARE:.1f}" == f"{abs(EMP_PCT_ABS):.1f}", (EMP_SHARE, EMP_PCT_ABS)
    rises_2026 = transforms.changes_in_year(cash_rows, 2026, +1)
    cash_start_2026 = transforms.level_before(cash_rows, "2026-01-01")
    cash_changes = [(d, lvl) for d, chg, lvl in cash_rows if chg != 0 and d >= "2023-03-08"] + [cash_rows[-1][::2]]
    cash_months = [f"{y}-{m:02d}" for y in range(2023, 2027) for m in range(1, 13)]
    cash_series = {m: x for m, x in transforms.step_series([(d, lvl) for d, _, lvl in cash_rows], cash_months).items() if m >= "2023-04"}

    # Chart 1: monthly CPI
    c1 = line_chart("c1", [{"name": "CPI", "col": "--c-infl", "data": cpi_m}], 0, 6, 1,
                    {"2025-04": "Apr 2025", "2025-10": "Oct 2025", "2026-04": "Apr 2026", "2026-10": "Oct 2026"},
                    band=(2, 3, "RBA target range, 2 to 3%"))
    t1 = table(["Month", "Year-ended change, %"], [(mlabel(k), f1(v)) for k, v in cpi_m.items()])

    # Chart 2: measures, October
    measures = [("Goods", GOODS_OCT), ("All groups CPI", CPI_OCT), ("Services", SERV_OCT),
                ("Excluding volatile items", EXVOL_OCT), ("Trimmed mean", TM_OCT), ("Weighted median", WM_OCT)]
    c2 = hbar_chart("c2", measures, 0, 6, 1, "--c-infl", band=(2, 3, "RBA target range, 2 to 3%"))
    t2 = table(["Measure", "Year-ended change to Oct 2026, %"], [(a, f1(b)) for a, b in measures])

    # Chart 3: underlying quarterly
    c3 = line_chart("c3", [
        {"name": "Trimmed mean", "col": "--c-infl", "data": tm, "dy": -4},
        {"name": "Weighted median", "col": "--c-ink2", "data": wm, "dy": 6}],
        0, 7, 1, {"2019-Q1": "2019", "2021-Q1": "2021", "2023-Q1": "2023", "2025-Q1": "2025", "2026-Q3": "Sep 2026"},
        band=(2, 3, "RBA target range, 2 to 3%"))
    t3 = table(["Quarter", "Trimmed mean, year-ended %", "Weighted median, year-ended %"], [(qlabel(q), f1(tm[q]), f1(wm[q])) for q in quarters])

    # Chart 4: real wages
    c4 = vbar_chart("c4", real_wpi, -1.5, 1.5, 0.5, "--c-wage",
                    {"2023-Q3": "Sep 2023", "2024-Q3": "Sep 2024", "2025-Q3": "Sep 2025", "2026-Q3": "Sep 2026"},
                    {"2023-Q3", "2025-Q2", "2026-Q3"}, fmt=lambda v: fsign(v) + "%")
    t4 = table(["Quarter", "Wage Price Index, year-ended %", "CPI, year-ended %", "Real Wage Price Index, year-ended %, derived"],
               [(qlabel(q), f1(wpi[q]), f1(cpi_sa[q]), fsign(real_wpi[q])) for q in wpi_q])

    # Chart 5: labour small multiples
    SMW, SMH = 230, 170
    lab_x = {"2023-01": "2023", "2026-10": "Oct 2026"}
    def small(cid, name, data, lo, hi, stp):
        return line_chart(cid, [{"name": name, "col": "--c-lab", "data": data}], lo, hi, stp, lab_x,
                          w=SMW, h=SMH, ml=30, mr=44, fmt=lambda v: f"{v:.1f}%")
    c5a = small("c5a", "Unemployment rate", unemp, 3, 5.5, 0.5)
    c5b = small("c5b", "Employment to population ratio", emppop, 63, 65, 0.5)
    c5c = small("c5c", "Participation rate", partic, 66, 67.5, 0.5)
    t5 = table(["Month", "Unemployment rate, %", "Employment to population ratio, %", "Participation rate, %"],
               [(mlabel(m), f"{unemp[m]:.1f}", f"{emppop[m]:.1f}", f"{partic[m]:.1f}") for m in months_lf])

    # Chart 6: growth and income
    growth = [("Real GDP", GDP_Y), ("Real GDP per capita", GDPPC_Y), ("Real net national disposable income per capita", RNNDIPC_Y)]
    c6 = hbar_chart("c6", growth, 0, 2.5, 0.5, "--c-ink", fmt=lambda v: fsign(v) + "%", labw=300)
    t6 = table(["Measure", "Year-ended to Sep qtr 2026, %"], [(a, fsign(b)) for a, b in growth])

    # Chart 7: cash rate
    c7 = line_chart("c7", [{"name": "Cash rate target", "col": "--c-ink", "data": cash_series, "end": "4.85%"}],
                    3, 5.5, 0.5, {"2023-04": "Apr 2023", "2024-01": "2024", "2025-01": "2025", "2026-01": "2026", "2026-12": "Dec 2026"},
                    step=True, fmt=lambda v: f"{v:.2f}%")
    t7 = table(["Effective date (last row: latest decision, unchanged)", "Cash rate target, %"],
               [(dt.date.fromisoformat(d).strftime("%-d %B %Y"), f"{r:.2f}") for d, r in cash_changes])

    # ---------------------------------------------------------------- page text
    # Alternative views for the toggles
    c1q = line_chart("c1q", [{"name": "CPI", "col": "--c-infl", "data": cpi_sa}], -1, 8, 1,
                     {"2019-Q1": "2019", "2021-Q1": "2021", "2023-Q1": "2023", "2025-Q1": "2025", "2026-Q3": "Sep 2026"},
                     band=(2, 3, "RBA target range, 2 to 3%"))
    t1q = table(["Quarter", "Year-ended change, seasonally adjusted, %"], [(qlabel(q), f1(cpi_sa[q])) for q in quarters])
    c4n = line_chart("c4n", [
        {"name": "WPI", "col": "--c-wage", "data": wpi, "dy": -5},
        {"name": "CPI", "col": "--c-infl", "data": {q: cpi_sa[q] for q in wpi_q}, "dy": 7}],
        0, 6, 1, {"2023-Q3": "Sep 2023", "2024-Q3": "Sep 2024", "2025-Q3": "Sep 2025", "2026-Q3": "Sep 2026"})
    lab_x1 = {"2025-10": "Oct 2025", "2026-10": "Oct 2026"}
    yr = [m for m in months_lf if m >= "2025-10"]
    def small1(cid, name, data, lo, hi, stp):
        return line_chart(cid, [{"name": name, "col": "--c-lab", "data": {m: data[m] for m in yr}}], lo, hi, stp, lab_x1,
                          w=SMW, h=SMH, ml=30, mr=44, fmt=lambda v: f"{v:.1f}%")
    c5a1 = small1("c5a1", "Unemployment rate", unemp, 3.5, 5, 0.5)
    c5b1 = small1("c5b1", "Employment to population ratio", emppop, 63, 64.5, 0.5)
    c5c1 = small1("c5c1", "Participation rate", partic, 66, 67.5, 0.5)
    t5b = table(["Month", "Unemployment rate, %", "Employment to population ratio, %", "Participation rate, %"],
                [(mlabel(m), f"{unemp[m]:.1f}", f"{emppop[m]:.1f}", f"{partic[m]:.1f}") for m in yr])
    c7y = line_chart("c7y", [{"name": "Cash rate target", "col": "--c-ink", "data": {m: v for m, v in cash_series.items() if m >= "2025-12"}, "end": "4.85%"}],
                     3.5, 5, 0.5, {"2025-12": "Dec 2025", "2026-06": "Jun 2026", "2026-12": "Dec 2026"},
                     step=True, fmt=lambda v: f"{v:.2f}%")

    def short_name(label):
        """Publisher and title, keeping the parts of an official title that themselves contain a comma."""
        parts = [x.strip() for x in label.split(",")]
        n = 2
        if parts[1].endswith(": National Income"):
            n = 3  # Australian National Accounts: National Income, Expenditure and Product
        elif len(parts) > 2 and parts[2].startswith("Australia"):
            n = 3  # Labour Force, Australia and Labour Force, Australia methodology
        return ", ".join(parts[:n])

    def cite(*items):
        parts = []
        for it in items:
            if isinstance(it, str):
                parts.append(f"<p>{it}</p>")
            else:
                label, url = it
                parts.append(f'<details class="src"><summary>{esc(short_name(label))}</summary><p>{esc(label)}. <a href="{url}">Open the source</a></p></details>')
        return '<aside class="cite"><div class="srchead">Sources</div>' + "".join(parts) + "</aside>"

    def day(d):
        x = dt.date.fromisoformat(d)
        return x.strftime("%A ") + str(x.day) + x.strftime(" %B %Y")

    C_CPI = ("ABS, Consumer Price Index, Australia, October 2026, released 25 November 2026", CPI_REL)
    C_CPI_API = ("ABS Data API, monthly CPI, all groups, annual change, Australia (series 3.10001.10.50.M)", API_CPI_M)
    C_CPIQ_API = ("ABS Data API, quarterly CPI, seasonally adjusted annual change: CPI, trimmed mean and weighted median (series 999901, 999902, 999903)", API_CPI_Q)
    C_LF = ("ABS, Labour Force, Australia, October 2026, released 19 November 2026", LF_REL)
    C_LFM = ("ABS, Labour Force, Australia methodology, October 2026, sampling error ranges", LF_METH)
    C_LF_API = ("ABS Data API, Labour Force, seasonally adjusted: unemployment rate, employment to population ratio, participation rate (series M13, M16, M12)", API_LF)
    C_WPI = ("ABS, Wage Price Index, Australia, September 2026, released 18 November 2026", WPI_REL)
    C_NA = ("ABS, Australian National Accounts: National Income, Expenditure and Product, September 2026, released 2 December 2026", NA_REL)
    C_MR = ("RBA, Statement by the Monetary Policy Board, Monetary Policy Decision, media release 2026-33, 8 December 2026", RBA_MR)
    C_CASH = ("RBA, Cash Rate Target, table of changes", RBA_CASH)
    C_SMP = ("RBA, Statement on Monetary Policy, November 2026, Outlook, forecast table", RBA_SMP)
    C_SCHED = ("RBA, Schedules and Events", RBA_SCHED)
    C_BOARD = ("RBA, Monetary Policy Board meeting schedules", RBA_BOARD)
    DER = '<span class="der">Calculated</span>'
    C_DTARGET = ("RBA, The Dual Mandate of Monetary Policy, explainer: the inflation target of 2 to 3% a year, measured by the CPI", D_TARGET)
    C_DTRIM = ("ABS, Underlying Inflation Measures: Explaining the Trimmed Mean and Weighted Median", D_TRIM)
    C_DLFF = ("ABS, Labour Statistics: Concepts, Sources and Methods, 2023, the labour force framework", D_LFF)
    C_DTS = ("ABS, Statistical Language, Time Series Data: seasonally adjusted and trend estimates", D_TS)
    C_DRNNDI = ("ABS, National Accounts Concepts, Sources and Methods, 2020 to 2021 edition, Real income measures", D_RNNDI)
    C_DNAG = ("ABS, National Accounts Concepts, Sources and Methods, 2020 to 2021 edition, Glossary: GDP, chain volume, saving ratio", D_NAG)


    # ---------------------------------------------------------------- new sections and glossary
    G = glossary.Glossary()

    def fig(cid, title, views, src):
        seg = ""
        if len(views) > 1:
            seg = '<div class="seg" role="group" aria-label="Change view">' + "".join(
                f'<button type="button" data-v="{v["key"]}" aria-pressed="{"true" if i == 0 else "false"}">{v["label"]}</button>'
                for i, v in enumerate(views)) + "</div>"
        body = "".join(
            f'<div class="view" data-v="{v["key"]}"{"" if i == 0 else " hidden"}><div class="fsub">{v["sub"]}</div>{v.get("legend", "")}{v["svg"]}{v["tbl"]}</div>'
            for i, v in enumerate(views))
        return f'''<figure id="{cid}" data-src="{esc(src)}"><figcaption><div class="ftitle" id="{cid}-t">{title}</div>{seg}</figcaption>{body}</figure>'''

    def V(key, label, sub, svg, tbl, lg=""):
        return {"key": key, "label": label, "sub": sub, "svg": svg, "tbl": tbl, "legend": lg}

    def legend(items):
        return '<div class="legend">' + "".join(f'<span><i style="background:var({c})"></i>{n}</span>' for n, c in items) + "</div>"

    reg = v["reg"]
    kit = Kit(G=G, cite=cite, fig=fig, V=V, url=url, title={k: s.title for k, s in reg.items()})
    bor, wld, tsy = borrowing.load(), world.load(), treasury.load()
    SECTION_VALUES = {k2: x for k2, x in {**bor, **wld, **tsy}.items() if k2.isupper()}
    HOUSING_CREDIT, CA_BN, CA_PREV_BN = bor["HOUSING_CREDIT"], wld["CA_BN"], wld["CA_PREV_BN"]

    SUB5 = "Monthly, seasonally adjusted. Unemployment rate as a % of the labour force. Employment to population ratio and participation rate as a % of the civilian population aged 15 and over"
    SMT5 = ("Unemployment rate, %", "Employment to population ratio, %", "Participation rate, %")
    wpi_next = next(e["date"] for e in v["calendar"] if e["source"] == "abs_wpi_release" and e["date"] > EDITION_DATE)
    WPI_NEXT = dt.date.fromisoformat(wpi_next).strftime("%-d %B %Y")

    # ---------------------------------------------------------------- front page
    ur_prev = unemp[months_lf[-2]]
    TARGET = f"{TARGET_LO} to {TARGET_HI}%"
    G.scope()  # Summary panel. Each panel gives a term its definition button on its own first use
    PART_YAGO, PART_NOW = partic["2025-10"], partic[months_lf[-1]]
    FC = lambda key, y="2026_27", src="myefo": fdec(tsy["fc"][(key, y, src)])
    exec_overview = (f"Inflation is rising again while output per person has barely grown. Headline {G('cpi', 'CPI')} inflation reached {CPI_OCT}% over the year to October 2026, "
                     f"and {G('underlying_inflation', 'underlying inflation')} of {TM_OCT}% shows the pressure is broader than fuel and electricity. "
                     f"Unemployment has risen, pay is falling behind prices, and the Monetary Policy Board has raised the cash rate target {words(rises_2026)} times in 2026, to {CASH_NOW:.2f}%. "
                     f"Treasury forecasts inflation to remain above the RBA’s {TARGET} target range over the year to the June quarter 2027.")
    findings = [
        f"<strong><a href=\"#external\">External sector:</a></strong> The {G('current_account')} deficit widened to ${abs(CA_BN):.1f} billion in the September quarter 2026, "
        f"from ${abs(CA_PREV_BN):.1f} billion in the June quarter, even though the {G('terms_of_trade')} rose {wld['TOT_Q']}%.",
        f"<strong><a href=\"#activity\">Activity:</a></strong> Real {G('gdp', 'GDP')} grew {GDP_Y}% over the year to the September quarter 2026, but real {G('gdp_per_capita', 'GDP per capita')} "
        f"grew only {GDPPC_Y}%, as population growth of about {pop_growth:.1f}% did most of the lifting.",
        f"<strong><a href=\"#labour\">Labour market:</a></strong> The {G('unemployment_rate')} rose from {ur_year_ago:.1f}% to {ur_now:.1f}% over the year to October 2026 "
        f"while the {G('participation_rate')} fell, pointing to weaker demand for workers.",
        f"<strong><a href=\"#wages\">Wages:</a></strong> The {G('wpi', 'Wage Price Index')} rose {WPI_SEP}% over the year to the September quarter 2026, below seasonally adjusted CPI inflation of "
        f"{f1(cpi_sa['2026-Q3'])}%, so {G('real', 'real')} wages fell by about {abs(real_wpi_sep26):.1f}%.",
        f"<strong><a href=\"#inflation\">Inflation:</a></strong> Headline CPI inflation rose to {CPI_OCT}% in October 2026, above the {TARGET} {G('inflation_target', 'target range')}, "
        f"and {G('trimmed_mean', 'trimmed mean')} inflation of {TM_OCT}% shows the rise is not confined to fuel.",
        f"<strong><a href=\"#policy\">Monetary policy:</a></strong> The {G('cash_rate_target')} was raised {words(rises_2026)} times in 2026, to {CASH_NOW:.2f}%, and held on 8 December. "
        f"The value of new home loans fell {abs(bor['NEW_LOANS_Q'])}% in the September quarter.",
        f"<strong><a href=\"#outlook\">Outlook:</a></strong> MYEFO (11 December) forecasts CPI inflation of {FC('cpi')}% over the year to the June quarter 2027 and an unemployment rate of "
        f"{FC('unemployment_rate')}% in that quarter, revised up from {FC('cpi', src='budget')}% and {FC('unemployment_rate', src='budget')}% in the May Budget.",
    ]
    q_answer = (f"Yes. Over the year to the September quarter 2026, the seasonally adjusted CPI rose {f1(cpi_sa['2026-Q3'])}% "
                f"and the Wage Price Index rose {WPI_SEP}%, so real wages fell by about {abs(real_wpi_sep26):.1f}%. "
                f"Monthly figures show headline inflation has since risen from {CPI_SEP}% over the year to September to {CPI_OCT}% over the year to October.")

    last_change = [d for d, chg, _ in cash_rows if chg != 0][-1]
    last_change_lab = dt.date.fromisoformat(last_change).strftime("%-d %b %Y")

    def recent(rows, cap, fmt=lambda v: f1(v) + "%", last=True, yago=False):
        """A short table for an indicator card: a caption that names the basis, then one row per period (oldest first)
        or per measure. last marks the latest row, yago sets the year-earlier first row apart from the latest periods."""
        def cls(i):
            return "rpr" + (" yago" if yago and i == 0 else "") + (" last" if last and i == len(rows) - 1 else "")
        items = "".join(f'<div class="{cls(i)}"><dt>{esc(p)}</dt><dd>{esc(fmt(x))}</dd></div>' for i, (p, x) in enumerate(rows))
        return f'<div class="trend"><div class="tcap">{esc(cap)}</div><dl class="rp">{items}</dl></div>'

    def picks(data, label):
        """The same period a year earlier and the latest three periods."""
        keys = list(data)
        back = 4 if "-Q" in keys[-1] else 12
        if back == 4:
            label = lambda k, f=label: f(k).replace(" ", " qtr ", 1)  # Sep qtr 2026, as the ABS and RBA write quarters
        chosen = [keys[-1 - back]] + keys[-3:]
        return [(label(k), data[k]) for k in chosen]

    usd = lambda v: f"{'−' if v < 0 else ''}${abs(v) / 1000:.1f}b"
    cash_recent = [(dt.date.fromisoformat(d).strftime("%-d %b %Y"), r) for d, r in cash_changes[:-1] if d >= "2026-01-01"]
    scoreboard = [
        ("CPI inflation, year-ended", f"{CPI_OCT}%", "Oct 2026, monthly CPI, original", f"RBA target range {TARGET}",
         recent(picks(cpi_m, mlabel), "Year-ended, monthly", yago=True), (C_CPI[1], "ABS CPI, 25 Nov 2026")),
        ("Trimmed mean inflation, year-ended", f"{TM_OCT}%", "Oct 2026, monthly CPI, seasonally adjusted", f"RBA target range {TARGET}",
         recent(picks(tm, qlabel), "Quarterly CPI, year-ended, seasonally adjusted", last=False, yago=True), (C_CPI[1], "ABS CPI, 25 Nov 2026")),
        ("Unemployment rate", f"{ur_now:.1f}%", "Oct 2026, monthly, seasonally adjusted", f"ABS trend estimate {UR_TREND}%",
         recent(picks(unemp, mlabel), "Monthly, seasonally adjusted", yago=True), (C_LF[1], "ABS Labour Force, 19 Nov 2026")),
        ("Real Wage Price Index growth, year-ended", f"{fsign(real_wpi_sep26)}%", "Sep qtr 2026, WPI deflated by CPI, seasonally adjusted", f"WPI {WPI_SEP}%, CPI {f1(cpi_sa[wpi_q[-1]])}%",
         recent(picks(real_wpi, qlabel), "Year-ended, quarterly", lambda v: fsign(v) + "%", yago=True), (C_WPI[1], "Derived from ABS WPI and CPI")),
        ("Real GDP per capita growth, year-ended", f"{fsign(GDPPC_Y)}%", "Sep qtr 2026, chain volume measures, seasonally adjusted", f"Implied population growth about {pop_growth:.1f}%",
         recent([("Real GDP", GDP_Y), ("Real GDP per capita", GDPPC_Y), ("Real NNDI per capita", RNNDIPC_Y)], "Year-ended to Sep qtr 2026", lambda v: fsign(v) + "%", last=False),
         (C_NA[1], "ABS National Accounts, 2 Dec 2026")),
        ("Cash rate target", f"{CASH_NOW:.2f}%", f"Effective {last_change_lab}, unchanged on 8 Dec", f"{cash_start_2026:.2f}% at the start of 2026",
         recent(cash_recent, "Changes in 2026, by effective date", lambda v: f"{v:.2f}%"), (C_CASH[1], "RBA Cash Rate Target table, read 16 Dec 2026")),
        ("Housing credit growth, year-ended", f"{HOUSING_CREDIT}%", "Oct 2026, seasonally and break adjusted", f"{bor['HOUSING_CREDIT_PY']}% in Oct 2025",
         recent([("Housing", HOUSING_CREDIT), ("Business", bor["BUSINESS_CREDIT"]), ("Total credit", bor["TOTAL_CREDIT"])], "Year-ended to Oct 2026, by credit aggregate", last=False),
         (url["rba_fin_agg"], "RBA Financial Aggregates, 30 Nov 2026")),
        ("Current account balance", usd(CA_BN * 1000), "Sep qtr 2026, seasonally adjusted, current prices", f"Jun qtr 2026 revised to {usd(CA_PREV_BN * 1000)}",
         recent(picks(wld["ca"], qlabel), "Quarterly, seasonally adjusted", usd, yago=True), (url["abs_bop_release"], "ABS Balance of Payments, 1 Dec 2026")),
    ]

    def scoreboard_html():
        rows = "".join(
            f'<tr role="row"><th scope="row" role="rowheader">{a}</th><td role="cell" class="sv">{b}</td><td role="cell">{c}</td><td role="cell">{d}</td><td role="cell" class="sp">{e}</td><td role="cell"><a href="{f[0]}">{f[1]}</a></td></tr>'
            for a, b, c, d, e, f in scoreboard)
        return ('<div class="sbwrap"><table role="table" class="sb"><thead role="rowgroup"><tr role="row"><th role="columnheader">Indicator</th><th role="columnheader">Latest</th><th role="columnheader">Period and basis</th><th role="columnheader">Comparison</th>'
                f'<th role="columnheader">Recent periods</th><th role="columnheader">Source</th></tr></thead><tbody role="rowgroup">{rows}</tbody></table></div>')

    # ---------------------------------------------------------------- claims
    myefo_text = " ".join(q for q, _ in tsy["quotes"])
    MYEFO_URL = {q: u for q, u in tsy["quotes"]}
    fc = tsy["fc"]
    ur_jan = unemp["2026-01"]
    UR_JAN = round(ur_jan, 1)
    G.scope()  # Statements panel
    CPI_EXVOL_GAP = round(CPI_OCT - EXVOL_OCT, 1)
    rba_claims = [
        ("Inflation remains elevated and recent data confirm that it is broadly based",
         f"Every underlying measure was above the {TARGET} target in the year to October: trimmed mean {TM_OCT}%, {G('weighted_median')} {WM_OCT}%, {G('excluding_volatile', 'excluding volatile items')} {EXVOL_OCT}%. Services prices rose {SERV_OCT}% and goods prices {GOODS_OCT}%.",
         "Consistent", [C_CPI]),
        ("the prices of domestic fuels remain high and these costs are being passed through to prices of other goods and services",
         f"Fuel cost {FUEL_OCT}% more than a year earlier. Prices excluding fuel, fruit and vegetables still rose {EXVOL_OCT}%. The data show broad rises but cannot show fuel is the cause.",
         "Partly supported", [C_CPI]),
        ("The unemployment rate has risen a bit more than expected and is projected to rise further.",
         f"October’s rate was {ur_now:.1f}%, against the RBA’s November forecast of {SMP_UR_DEC26}% for the December quarter. The ABS {G('trend', 'trend')} estimate is {UR_TREND}%.",
         "Consistent", [C_LF_API, C_SMP]),
        ("the demand for labour has continued to ease",
         f"The share of adults with a job fell from {ep_year_ago:.1f}% to {ep_now:.1f}% between October 2025 and October 2026. Hours worked fell {abs(HOURS_Q)}% in the September quarter.",
         "Consistent", [C_LF_API, C_NA]),
        ("growth in overall business investment has been strong",
         f"{G('business_investment', 'Private business investment')} rose {BUS_INV_Q}% in the September quarter and {BUS_INV_Y}% over the year, after price changes.",
         "Consistent", [C_NA]),
        ("it is expected to return to the top of the 2–3 per cent target band in late 2027",
         f"A forecast. The RBA’s November {G('statement_on_monetary_policy', 'Statement')} has prices rising {SMP_CPI_DEC27}% and the trimmed mean {SMP_TM_DEC27}% in the year to the December quarter of 2027.",
         "Not yet testable", [C_SMP]),
    ]
    tsy_claims = [
        ("The unemployment rate has already increased from 4.1 per cent in January to 4.9 per cent in October 2026.",
         f"The ABS series shows {UR_JAN:.1f}% in January 2026 and {ur_now:.1f}% in October 2026.",
         "Consistent", [C_LF_API]),
        ("Recent increases in fuel prices largely explain the lift in headline inflation to 4.9 per cent in October 2026.",
         f"Fuel cost {FUEL_OCT}% more than a year earlier. Headline inflation of {CPI_OCT}% was {CPI_EXVOL_GAP:.1f} percentage point above inflation excluding fuel, fruit and vegetables, at {EXVOL_OCT}%. These figures cannot show how much of the rise from {CPI_SEP}% in September came from fuel.",
         "Partly supported", [C_CPI]),
        ("This is expected to support the return of real wage growth by the end of 2027 as inflationary pressures ease.",
         f"A forecast. Treasury’s own figures have pay and prices both rising {fdec(fc[('wpi', '2026_27', 'myefo')])}% in the year to June 2027, then pay {fdec(fc[('wpi', '2027_28', 'myefo')])}% and prices {fdec(fc[('cpi', '2027_28', 'myefo')])}% in the year to June 2028.",
         "Not yet testable", []),
    ]
    assert abs(ur_jan - 4.1) < 0.05 and round(ur_now, 1) == 4.9, "MYEFO unemployment claim no longer matches the data"
    claims = rba_claims  # the RBA claims keep their original name for the tests
    statement_text = " ".join(stmt.values())
    for quote, *_ in rba_claims:
        assert checks.quote_found(quote, statement_text), quote
    for quote, *_ in tsy_claims:
        assert checks.quote_found(quote, myefo_text), quote
    all_claims = rba_claims + tsy_claims
    tally = {k: sum(1 for c in all_claims if c[2] == k) for k in ("Consistent", "Partly supported", "Not yet testable")}

    def claims_html(items, src):
        out = []
        for quote, data, verdict, cites in items:
            cls = {"Consistent": "v-ok", "Partly supported": "v-part", "Not yet testable": "v-na"}[verdict]
            first = src(quote)
            out.append(f'''<div class="row claim"><div class="main">
    <blockquote>“{esc(quote)}”</blockquote>
    <p class="data"><span class="verdict {cls}">{verdict}</span> {data}</p></div>{cite(first, *cites)}</div>''')
        return "".join(out)

    cite_for = {"abs_lf_release": C_LF, "rba_schedules": C_SCHED, "abs_cpi_release": C_CPI,
                "rba_board_schedule": C_BOARD, "abs_wpi_release": C_WPI, "abs_na_release": C_NA}
    for sid in ("rba_fin_agg", "abs_itgs_release", "abs_lending_release", "abs_bop_release"):
        cite_for[sid] = (kit.title[sid], url[sid])
    watch = sorted((e["date"], e["title"], e["why"], cite_for[e["source"]]) for e in v["calendar"] if e["date"] > EDITION_DATE)

    def watch_html():
        out = ['<ol class="watch">']
        for d, what, why, c in watch:
            out.append(f'<li><div class="wdate">{day(d)}</div><div class="wwhat">{what}</div><div class="wwhy">{why} <a href="{c[1]}">Source</a></div></li>')
        out.append("</ol>")
        return "".join(out)

    def qlong(q):
        y, n = q.split("-Q"); return f"the {MONTH[int(n)*3-1]} quarter of {y}"
    first_pos_lab = qlong(first_pos); last_pos_lab = qlong(last_pos)
    tm_high = f"{MONTH[int(tm_high_since[-1])*3-1]} quarter of {tm_high_since[:4]}"

    # ---------------------------------------------------------------- figures that back the analysis text
    tm_recent = {q: x for q, x in tm.items() if q >= "2024-Q3"}
    tm_trough_q = min(tm_recent, key=tm_recent.get)
    TM_TROUGH, tm_trough_lab = tm_recent[tm_trough_q], qlong(tm_trough_q)
    assert TARGET_LO <= TM_TROUGH <= TARGET_HI, "trimmed mean low point no longer inside the target range"
    assert min(TM_OCT, WM_OCT, EXVOL_OCT) > TARGET_HI, "underlying measures no longer all above the target range"
    assert PART_NOW < PART_YAGO and ep_now < ep_year_ago and ur_now > ur_year_ago, "labour market story no longer holds"
    wpi_2y = [wpi[q] for q in wpi_q[-8:]]
    WPI_LO, WPI_HI = min(wpi_2y), max(wpi_2y)
    assert WPI_HI - WPI_LO <= 0.5, "pay growth no longer steady"
    CPI_SA_NOW, CPI_SA_YAGO = cpi_sa[wpi_q[-1]], cpi_sa[wpi_q[-5]]
    assert CPI_SA_NOW > CPI_SA_YAGO
    assert fc[("wpi", "2026_27", "myefo")] == fc[("cpi", "2026_27", "myefo")] and fc[("wpi", "2027_28", "myefo")] > fc[("cpi", "2027_28", "myefo")]
    assert TARGET_LO <= SMP_CPI_DEC27 <= TARGET_HI
    assert bor["NEW_LOANS_Q"] < 0 and bor["INVESTOR_LOANS_Q"] < bor["NEW_LOANS_Q"]
    assert wld["TOT_Q"] > 0 and CA_BN < CA_PREV_BN and wld["AUD_USD"] < wld["AUD_M"] and wld["GOODS_BAL"] < wld["GOODS_BAL_PREV"]
    assert pop_growth > GDP_Y / 2, "population growth no longer accounts for most of GDP growth"
    aud = wld["aud"]; AUD_SEP = aud["2026-09"]
    assert AUD_SEP > aud["2026-10"] > aud["2026-11"] > wld["AUD_USD"], "dollar no longer falling each month since September"
    stmt_text = " ".join(stmt.values())
    for frag in ("are restrictive", "weighing on domestic activity", "will remain above 3 per cent for most of 2027", "the demand for labour has continued to ease"):
        assert checks.quote_found(frag, stmt_text), frag
    cal = {e["title"]: e["date"] for e in v["calendar"]}
    when = lambda t: dt.date.fromisoformat(cal[t]).strftime("%-d %B %Y")
    C_ITGS = ("ABS, " + kit.title["abs_itgs_release"], url["abs_itgs_release"])
    C_BOP = ("ABS, " + kit.title["abs_bop_release"], url["abs_bop_release"])
    C_FX = ("RBA, " + kit.title["rba_exchange_rates"], url["rba_exchange_rates"])
    C_AGG = ("RBA, " + kit.title["rba_fin_agg"], url["rba_fin_agg"])
    C_LEND = ("ABS, " + kit.title["abs_lending_release"], url["abs_lending_release"])
    C_MYEFO = ("Treasury, MYEFO 2026-27, " + kit.title["treasury_myefo"], url["treasury_myefo"])
    lede = lambda text, *cites: f'<section class="row"><div class="main"><p class="lede">{text}</p></div>{cite(*cites)}</section>'

    # ---------------------------------------------------------------- panels: the world economy, activity, jobs, prices, the policy response, the outlook
    TABS = [("summary", "Summary", "Executive summary"),
            ("external", "External", "Balance of payments and the exchange rate"),
            ("activity", "Activity", "Domestic economic activity"),
            ("labour", "Labour", "Labour market and wages"),
            ("inflation", "Inflation", "Inflation"),
            ("policy", "Policy", "Monetary policy and financial conditions"),
            ("outlook", "Outlook", "Economic outlook"),
            ("statements", "Policy statements", "Policy statements checked against the data"),
            ("about", "About", "About this report")]

    summary = f'''
    <section class="row lead"><div class="main">
      <h2 class="sub exec">Executive summary</h2>
      <p class="answer">{exec_overview}</p>
      <ul class="findings">{"".join(f"<li>{x}</li>" for x in findings)}</ul>
    </div>{cite(C_CPI, C_LF_API, C_WPI, C_NA, C_MR, C_AGG, C_LEND, C_BOP, C_MYEFO)}</section>

    <section class="row"><div class="main">
      <div class="qlab">In focus</div>
      <h2 class="q">Wages growth and inflation</h2>
      <p class="answer">{q_answer}</p>
    </div>{cite(DER, C_WPI, C_CPIQ_API, C_CPI)}</section>

    <section class="row"><div class="main">
      <h2 class="sub">Key economic indicators</h2>
      {scoreboard_html()}
      <p class="strip"><a href="#claims">{len(all_claims)} official statements assessed against the data</a>: {tally["Consistent"]} consistent, {tally["Partly supported"]} partly supported, {tally["Not yet testable"]} not yet testable.</p>
    </div><aside class="cite"><p>Each source links to its release. Recent periods show the same period a year earlier and the latest three periods, where available.</p></aside></section>'''

    G.scope()
    external = f'''
    <h2 class="sec" id="world">Balance of payments and the exchange rate</h2>
    {lede(f"Australia is spending more on imported fuel. The ABS reports that fuel imports rose and metal ore exports fell in October, which shrank the goods surplus. "
          f"In the September quarter export prices rose faster than import prices, lifting the {G('terms_of_trade')}, yet the {G('current_account')} deficit still widened. "
          f"The Australian dollar has fallen from a monthly average of US${AUD_SEP:.2f} in September to US${wld['AUD_USD']:g} on {wld['FX_DATE'].replace('Dec', 'December')}, which makes imports dearer in Australian dollars. "
          f"Dearer fuel and a lower dollar both tend to add to the price pressure shown under Inflation.", C_ITGS, C_BOP, C_FX, ("BIS data API, " + kit.title["bis_xru_m"], url["bis_xru_m"]))}
    {world.build(kit, wld)}'''

    G.scope()
    activity = f'''
    <h2 class="sec" id="growth">Domestic economic activity</h2>
    {lede(f"The economy is growing, but mostly because there are more people. Real {G('gdp', 'GDP')} rose {GDP_Y}% over the year to the September quarter 2026, "
          f"while real {G('gdp_per_capita', 'GDP per capita')} rose only {GDPPC_Y}%, implying population growth of about {pop_growth:.1f}%. "
          f"{G('rnndi', 'Real net national disposable income per capita')} rose {RNNDIPC_Y}%. It measures the buying power of income received by all Australian residents, including businesses and government, not only households. "
          f"Output per person grew {GDPPC_Y}% over the year, and real income per person barely moved.", C_NA, DER + ": population growth implied by growth in GDP and in GDP per capita")}
    <section class="row"><div class="main">
    {fig("c6", f"Real GDP grew {GDP_Y}% over the year, but real net national disposable income per capita rose only {RNNDIPC_Y}%", [V("a", "", f"Year-ended % change to the September quarter 2026, seasonally adjusted. GDP and GDP per capita in {G('chain_volume', 'chain volume measures')}, net national disposable income in real income measures", c6, t6)],
        "ABS National Accounts, September quarter 2026, released 2 December 2026")}
    <p>Households saved {SAVING}% of their income in the September quarter (the {G('saving_ratio', 'saving ratio')}), down from {SAVING_DEC25}% in the December quarter of 2025. Saving less lets households keep spending when income stalls, though these data alone do not show why the ratio fell.</p>
    <p>Businesses are the stronger side. {G('business_investment', 'Private business investment')} rose {BUS_INV_Q}% in the September quarter and {BUS_INV_Y}% over the year, after price changes.</p>
    </div>{cite(C_NA)}</section>'''

    G.scope()
    labour = f'''
    <h2 class="sec" id="jobs">Labour market and wages</h2>
    {lede(f"There is more spare capacity in the labour market than a year ago. The {G('unemployment_rate')} rose from {ur_year_ago:.1f}% to {ur_now:.1f}% between October 2025 and October 2026, "
          f"and the {G('participation_rate')} fell from {PART_YAGO:.1f}% to {PART_NOW:.1f}%, so the rise did not come from more people looking for work. "
          f"That is consistent with the Board’s view on 8 December that the demand for labour has continued to ease. Pay growth has held steady, so falling real wages reflect faster price rises, not slower pay rises.",
          C_LF_API, C_MR, C_WPI)}
    <section class="row"><div class="main">
    {fig("c5", f"The unemployment rate rose from {ur_year_ago:.1f}% to {ur_now:.1f}% over the year to October 2026 and the employment to population ratio fell", [
        V("a", "From Jan 2023", SUB5,
          f'<div class="sm"><div><div class="smt">{SMT5[0]}</div>{c5a}</div><div><div class="smt">{SMT5[1]}</div>{c5b}</div><div><div class="smt">{SMT5[2]}</div>{c5c}</div></div>', t5),
        V("y", "Past 12 months", SUB5,
          f'<div class="sm"><div><div class="smt">{SMT5[0]}</div>{c5a1}</div><div><div class="smt">{SMT5[1]}</div>{c5b1}</div><div><div class="smt">{SMT5[2]}</div>{c5c1}</div></div>', t5b)],
        "ABS Labour Force, October 2026, released 19 November 2026")}
    <p>October on its own shows no clear change. Employment fell an estimated {abs(EMP_CHG):,} ({EMP_SHARE:.1f}%) to {EMPLOYED:,} people, but the ABS’s {G('confidence_interval', f'{CI_LEVEL}% range')} runs from a fall of {abs(EMP_LO):,} to a rise of {EMP_HI:,}, so the monthly move may be sampling noise. The ABS {G('trend', 'trend estimate')} of the unemployment rate, which smooths out such noise, is {UR_TREND}%.</p>
    <p>Spare capacity goes beyond the unemployed. Over the year the {G('employment_to_population', 'share of adults with a job')} fell from {ep_year_ago:.1f}% to {ep_now:.1f}%. In October {G('underemployment_rate', 'underemployment')} was {UNDEREMP}% and {G('underutilisation_rate', 'underutilisation')} {UNDERUTIL}%, and hours worked fell {abs(HOURS_Q)}% in the September quarter.</p>
    </div>{cite(C_LF_API, C_LFM, C_LF, C_NA)}</section>
    <h3 class="secsub" id="wages">Wages</h3>
    <section class="row"><div class="main">
    {fig("c4", "Wages growth has again fallen behind inflation", [
        V("r", "Real WPI", "Wage Price Index deflated by CPI, year-ended % change, seasonally adjusted, quarterly. Derived from ABS data", c4, t4),
        V("n", "WPI and CPI", "Wage Price Index and CPI, year-ended % change, seasonally adjusted, quarterly", c4n, t4,
          legend([("Wage Price Index", "--c-wage"), ("All groups CPI", "--c-infl")]))],
        "ABS Wage Price Index, September 2026, released 18 November 2026, and ABS quarterly CPI")}
    <p>Annual growth in the {G('wpi', 'Wage Price Index')} has stayed between {WPI_LO}% and {WPI_HI}% for two years. Prices have not been as steady: seasonally adjusted {G('cpi', 'CPI')} inflation rose from {f1(CPI_SA_YAGO)}% to {f1(CPI_SA_NOW)}% over the year to the September quarter 2026.</p>
    <p>Wages growth exceeded inflation in every quarter from {first_pos_lab} to {last_pos_lab}, and has fallen short in the {words(neg_run)} quarters since. The {AWARD}% rise in {G('award_wages', 'award wages')} from 1 July 2026 did not close the gap. The next wage figures are due on {WPI_NEXT}.</p>
    </div>{cite(DER + " from the seasonally adjusted Wage Price Index and CPI annual changes", C_WPI, C_CPIQ_API)}</section>'''

    G.scope()
    inflation = f'''
    <h2 class="sec" id="prices">Inflation</h2>
    {lede(f"Inflation is rising again, and the rise is broad based. Headline {G('cpi', 'CPI')} inflation reached {CPI_OCT}% over the year to October 2026, up from {CPI_SEP}% in September. "
          f"Treasury says recent increases in fuel prices largely explain the lift. Fuel cost {FUEL_OCT}% more than a year earlier, and electricity {ELEC_OCT}% more. "
          f"Even so, services prices rose {SERV_OCT}% and every {G('underlying_inflation', 'underlying measure')} is above the {G('inflation_target', 'target range')}, so inflation excluding fuel is also above target. "
          f"The ABS says these measures give an indication of the medium-term path of inflation.", C_CPI, C_MYEFO, C_DTRIM)}
    <section class="row"><div class="main">
    {fig("c1", f"CPI inflation was {CPI_OCT}% over the year to October 2026, well above the RBA’s {TARGET} target range", [
        V("m", "Monthly CPI", "All groups CPI, year-ended % change, original, monthly", c1, t1),
        V("q", "Quarterly CPI", "All groups CPI, year-ended % change, seasonally adjusted, quarterly", c1q, t1q)],
        "ABS Consumer Price Index, October 2026, released 25 November 2026")}
    <p>Prices rose at least {min(CAPITALS.values())}% in every capital city, most in Hobart at {CAPITALS["Hobart"]}%, so the rise is national rather than local. Goods prices rose {GOODS_OCT}% over the year.</p>
    </div>{cite(C_CPI_API, C_CPI)}</section>
    <section class="row"><div class="main">
    {fig("c2", f"All CPI measures shown are above the RBA’s {TARGET} target range", [V("a", "", "Year-ended % change to October 2026, monthly CPI. Trimmed mean and weighted median seasonally adjusted", c2, t2)],
        "ABS Consumer Price Index, October 2026, released 25 November 2026")}
    <p>Even {G('excluding_volatile', 'excluding fruit, vegetables and fuel')}, prices rose {EXVOL_OCT}%. The {G('trimmed_mean', 'trimmed mean')} was {TM_OCT}% and the {G('weighted_median', 'weighted median')} {WM_OCT}%. With every measure above {TARGET_HI}%, the rise is not confined to a few volatile items, consistent with the Board’s description of inflation as broadly based on 8 December.</p>
    </div>{cite(C_CPI, C_MR)}</section>
    <section class="row"><div class="main">
    {fig("c3", f"Year-ended trimmed mean inflation has risen for {words(tm_rises)} consecutive quarters", [
        V("a", "", f"Trimmed mean and weighted median, year-ended % change, {G('seasonally_adjusted', 'seasonally adjusted')}, quarterly", c3, t3,
          legend([("Trimmed mean", "--c-infl"), ("Weighted median", "--c-ink2")]))],
        "ABS Consumer Price Index, quarterly series, via the ABS Data API")}
    <p>It reached a low of {f1(TM_TROUGH)}% in {tm_trough_lab}, inside the target range, and is now at its highest since the {tm_high}. The next monthly CPI, for November, is due on {when("Monthly CPI, November")}.</p>
    </div>{cite(C_CPIQ_API)}</section>'''

    G.scope()
    policy = f'''
    <h2 class="sec" id="borrowing">Monetary policy and financial conditions</h2>
    {lede(f"The Monetary Policy Board raised the {G('cash_rate_target')} {words(rises_2026)} times in 2026, from {cash_start_2026:.2f}% to {CASH_NOW:.2f}%, while inflation moved further above target. "
          f"The cash rate is now {REAL_CASH:.2f} {G('percentage_point', 'percentage points')} above trimmed mean inflation, so the real interest rate on this measure is positive. "
          f"The Board said on 8 December that financial conditions are restrictive and weighing on domestic activity. New borrowing has fallen: the value of new home loans fell {abs(bor['NEW_LOANS_Q'])}% in the September quarter. "
          f"The stock of credit, which adjusts more slowly, is still growing, led by business credit.", C_CASH, C_MR, DER + ": cash rate less October trimmed mean", C_LEND, C_AGG)}
    <section class="row"><div class="main">
    {fig("c7", f"The cash rate target was raised {words(rises_2026)} times in 2026, to {CASH_NOW:.2f}%", [
        V("a", "From Apr 2023", "Cash rate target, end of month to November 2026 and latest at 16 December 2026, %", c7, t7),
        V("y", "From Dec 2025", "Cash rate target, end of month to November 2026 and latest at 16 December 2026, %", c7y, t7)],
        "RBA cash rate target, read 16 December 2026")}
    <p>The RBA’s {G('monetary_policy_board', 'Monetary Policy Board')} held the rate on 8 December. The minutes of that meeting, due on {when("Minutes of Monetary Policy Meeting, December")}, will show what the Board weighed, and its next decision is on {when("Monetary Policy Board decision")}.</p>
    </div>{cite(C_CASH, C_MR, C_SCHED, C_BOARD)}</section>
    {borrowing.build(kit, bor)}'''

    G.scope()
    outlook = f'''
    <h2 class="sec" id="forecasts">Economic outlook</h2>
    {lede(f"The official forecasts expect these pressures to ease only slowly. In its mid-year update on 11 December, Treasury raised its forecast for CPI inflation over the year to the June quarter 2027 "
          f"to {FC('cpi')}%, from {FC('cpi', src='budget')}% in the May Budget, and expects the unemployment rate to reach {FC('unemployment_rate')}% in that quarter and {FC('unemployment_rate', '2027_28')}% a year later. "
          f"It forecasts the Wage Price Index and the CPI both rising {FC('wpi')}% over the year to the June quarter 2027, which leaves real wages about flat. "
          f"Over the year to the June quarter 2028 it forecasts pay rising {FC('wpi', '2027_28')}% and prices {FC('cpi', '2027_28')}%, which would lift real wages. "
          f"The RBA’s November forecasts, made before the October CPI, have inflation back inside the target range at {SMP_CPI_DEC27}% by the December quarter of 2027. "
          f"On 8 December the Board said inflation “will remain above 3 per cent for most of 2027”.", C_MYEFO, C_SMP, C_MR)}
    {treasury.build(kit, tsy)}
    <h3 class="secsub" id="watch">Upcoming releases</h3>
    <section class="row"><div class="main">{watch_html()}</div>{cite(C_SCHED, C_BOARD)}</section>'''

    G.scope()
    statements = f'''
    <h2 class="sec" id="claims">Policy statements checked against the data</h2>
    {lede(f"Most of what the Monetary Policy Board and Treasury said this month stands up against the data. Of the {words(len(all_claims))} statements tested, {words(tally['Consistent'])} are consistent with the data, "
          f"{words(tally['Partly supported'])} are partly supported and {words(tally['Not yet testable'])} are forecasts that cannot be tested yet. "
          f"Both partly supported statements concern fuel. The data show a large rise in fuel prices but cannot show how much of the wider rise in prices fuel caused.", C_MR, C_MYEFO)}
    <p class="intro">Quoted word for word. Consistent: the data agree. Partly supported: they back part of it. Not yet testable: a forecast.</p>
    <h3 class="claimsrc">Statement by the Monetary Policy Board, 8 December 2026</h3>
    {claims_html(rba_claims, lambda q: C_MR)}
    <h3 class="claimsrc">Mid-Year Economic and Fiscal Outlook 2026-27, 11 December 2026</h3>
    {claims_html(tsy_claims, lambda q: ("Treasury, Mid-Year Economic and Fiscal Outlook 2026-27, " + ("Part 1" if "01_Part_1" in MYEFO_URL[q] else "Part 2"), MYEFO_URL[q]))}'''

    about = f'''
    <h2 class="sec" id="about-h">About this report</h2>
    <h3 class="secsub" id="notcovered">Scope</h3>
    <section class="row"><div class="main"><p>This report covers national data only. It excludes state and regional data, housing prices and rents, detailed government spending, financial markets other than the cash rate and the exchange rate, and forecasts of its own.</p></div><aside class="cite"></aside></section>
    <h3 class="secsub" id="working">Methodology</h3>
    <section class="row"><div class="main"><ul class="working">
      <li>Every figure was read on 16 December 2026 from an official ABS, RBA, Treasury or BIS release, API or file, and stored with its address and retrieval time.</li>
      <li>Derived figures are computed in code: real wages growth is the Wage Price Index deflated by the CPI, population growth is GDP growth set against growth in GDP per capita, and the real cash rate gap is the cash rate target less trimmed mean inflation.</li>
      <li>Statements of cause are attributed to the agency that made them. Where the data cannot show a cause, the text says so.</li>
      <li>The RBA’s monthly lending rate, credit and exchange rate files could not be read here, so those sections use the latest published figures only.</li>
      <li>16 December 2026: added the key economic indicators, monetary policy and financial conditions, the balance of payments and the exchange rate, and the MYEFO forecasts. Definitions moved into pop ups. Labels revised to RBA, Treasury and ABS terminology. Key figures shown as decimals, and indicator cards show recent periods in place of small trend lines. Sections split into pages you can move between, running from the world economy to activity, jobs, prices, the policy response and the outlook, with analysis opening each one.</li>
    </ul></div><aside class="cite"></aside></section>'''

    content = dict(summary=summary, external=external, activity=activity, labour=labour, inflation=inflation,
                   policy=policy, outlook=outlook, statements=statements, about=about)

    def pager(i):
        prev = f'<a class="prev" href="#{TABS[i - 1][0]}"><span>Previous</span>{TABS[i - 1][2]}</a>' if i else ""
        nxt = f'<a class="next" href="#{TABS[i + 1][0]}"><span>Next</span>{TABS[i + 1][2]}</a>' if i < len(TABS) - 1 else ""
        return f'<nav class="pn" aria-label="Previous and next sections">{prev}{nxt}</nav>'

    tabs_nav = ('<nav class="tabs" aria-label="Report sections"><div class="tabsin">'
                + "".join(f'<a href="#{pid}"{" aria-current=\"page\"" if i == 0 else ""}>{lab}</a>' for i, (pid, lab, _) in enumerate(TABS))
                + "</div></nav>")
    def with_sources_below(html):
        """Moves each row's sources into one list at the bottom of the section."""
        items = []
        for inner in CITE_ASIDE.findall(html):
            for piece in CITE_ITEM.findall(inner):
                if piece not in items:
                    items.append(piece)
        html = CITE_ASIDE.sub("", html)
        if not items:
            return html
        return (html + '<section class="row srcs" aria-label="Sources"><div class="main cite">'
                '<h3 class="srchead">Sources</h3><div class="srclist">' + "".join(items) + "</div></div></section>")

    panels = "".join(f'<section class="panel" id="{pid}" aria-label="{esc(title)}">{with_sources_below(content[pid])}{pager(i)}</section>'
                     for i, (pid, _, title) in enumerate(TABS))

    body = f'''
    {tabs_nav}
    <header class="mast">
      <div class="kicker">Australian Macroeconomic Report</div>
      <h1>December 2026</h1>
      <div class="dateline">Data as at 16 December 2026</div>
    </header>
    {panels}
    <footer>Built from official data published up to 16 December 2026.</footer>
    {G.popovers()}
    '''

    # Page styles, written mobile first
    CSS = """
:root{color-scheme:light dark;
--bg:light-dark(#ffffff,#121212);--ink:light-dark(#121212,#ececec);--ink2:light-dark(#666666,#9c9c9c);
--rule:light-dark(#e2e2e2,#2e2e2e);--grid:light-dark(#e7e7e7,#303030);--axis:light-dark(#c2c2c2,#474747);
--band:light-dark(rgba(37,125,224,.09),rgba(51,140,237,.16));
--c-infl:light-dark(#257de0,#338ced);--c-wage:light-dark(#d9570f,#e76624);--c-lab:light-dark(#008f72,#00a888);
--c-ink:var(--ink);--c-ink2:var(--ink2);--link:light-dark(#326891,#8ab4d8);
--scrim:light-dark(rgba(0,0,0,.32),rgba(0,0,0,.6));--sheet:light-dark(#ffffff,#1c1c1c);
--serif:'Source Serif 4',Georgia,serif;--sans:'Libre Franklin','Helvetica Neue',Arial,sans-serif;--num:'Inter',system-ui,sans-serif}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--serif);font-size:19px;line-height:1.55;padding:0 20px 60px}
p,li,blockquote{text-wrap:pretty}
h1,h2,h3,.ftitle{text-wrap:balance}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
:where(a,button,summary):focus-visible{outline:2px solid var(--link);outline-offset:2px;border-radius:2px}
.mast{max-width:920px;margin:0 auto;padding:36px 0 18px;border-bottom:1px solid var(--ink);text-align:center}
.kicker{font-family:var(--sans);font-weight:700;letter-spacing:.08em;text-transform:uppercase;font-size:13px}
h1{font-family:var(--serif);font-weight:600;font-size:44px;margin:6px 0 4px;line-height:1.1}
.dateline{font-family:var(--sans);font-size:13px;color:var(--ink2)}
.row{display:grid;grid-template-columns:minmax(0,1fr);max-width:720px;margin:0 auto}
.main{min-width:0}
.cite{font-family:var(--sans);font-size:13px;line-height:1.45;color:var(--ink2);padding-top:6px}
.srcs{margin-top:28px;padding-top:14px;border-top:1px solid var(--rule)}
.srclist{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));column-gap:28px}
.cite p{margin:0 0 8px}.der{display:inline-block;font-weight:600;color:var(--ink)}
.lead{padding-top:34px}
.qlab{font-family:var(--sans);font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--ink2)}
h2.q{font-family:var(--serif);font-size:34px;line-height:1.18;font-weight:600;margin:8px 0 14px}
.answer{font-size:21px;margin:0 0 6px}
h2.sec{max-width:920px;margin:52px auto 6px;font-family:var(--sans);font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;border-top:1px solid var(--ink);padding-top:10px;scroll-margin-top:12px}
.intro{max-width:920px;margin:0 auto 10px;font-size:17px;color:var(--ink2)}
@media (min-width:900px){.intro{padding-right:284px}}
figure{margin:22px 0 14px}
.ftitle{font-family:var(--sans);font-weight:700;font-size:19px;line-height:1.3}
.fsub{font-family:var(--sans);font-size:14px;color:var(--ink2);margin:3px 0 10px}
.legend{font-family:var(--sans);font-size:13px;margin-bottom:6px;display:flex;flex-wrap:wrap;gap:4px 16px}
.legend i{display:inline-block;width:14px;height:3px;vertical-align:middle;margin-right:6px;border-radius:2px}
.legend i.lg-band{height:12px;background:var(--band);border-radius:2px;box-shadow:inset 0 0 0 1px light-dark(rgba(37,125,224,.35),rgba(51,140,237,.5))}
.lg-m{display:none}
/* charts: desktop SVG (.chart-d) by default, phone SVG (.chart-m) below 520px */
svg.chart{width:100%;max-width:600px;height:auto;display:block;overflow:visible;touch-action:pan-y pinch-zoom;-webkit-tap-highlight-color:transparent}
svg.chart-m{display:none}
svg text{font-family:var(--num);font-size:11px;fill:var(--ink2);font-variant-numeric:tabular-nums}
.ytick{text-anchor:end}.grid{stroke:var(--grid);stroke-width:1}.axis{stroke:var(--axis);stroke-width:1}
.band{fill:var(--band)}
.bandlab{font-family:var(--sans);font-size:11px;paint-order:stroke;stroke:var(--bg);stroke-width:3px;stroke-linejoin:round}
.ln{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.dot{stroke:var(--bg);stroke-width:2}
text.endlab,text.vallab{fill:var(--ink);font-weight:600;font-size:12px;paint-order:stroke;stroke:var(--bg);stroke-width:3px;stroke-linejoin:round}
text.vallab.mid{text-anchor:middle}
text.barlab{text-anchor:end;fill:var(--ink);font-family:var(--sans);font-size:12px}
.hit{fill:transparent}.xh{stroke:var(--axis);stroke-width:1;opacity:0}
svg.chart :is(line,path,circle,text){pointer-events:none}
.bar{transition:opacity .12s}
.bar:hover{opacity:.8}
svg.chart.has-on .bar:not(.on){opacity:.45}
.sm{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px}
.sm svg.chart-d text{font-size:15px}
.sm svg.chart-d text.endlab{font-size:15px}
.smt{font-family:var(--sans);font-size:13px;font-weight:600;margin-bottom:2px}
details.tbl{font-family:var(--sans);font-size:13px;margin-top:8px;overflow-x:auto}
details.tbl summary{cursor:pointer;color:var(--link);list-style:none;display:flex;align-items:center;min-height:32px;width:fit-content}
details.tbl summary::before{content:"";width:0;height:0;border-style:solid;border-width:5px 0 5px 8px;border-color:transparent transparent transparent currentColor;margin-right:8px;transition:transform .12s}
details.tbl[open] summary::before{transform:rotate(90deg)}
details.tbl summary::-webkit-details-marker{display:none}
details.tbl table{border-collapse:collapse;margin-top:8px;font-family:var(--num);font-variant-numeric:tabular-nums;font-size:12.5px}
details.tbl th,details.tbl td{padding:3px 12px 3px 0;text-align:left;border-bottom:1px solid var(--rule)}
details.tbl :is(th,td):not(:first-child){text-align:right}
details.tbl th{font-family:var(--sans);font-weight:600;font-size:12px;vertical-align:bottom}
.claim{padding:16px 0;border-bottom:1px solid var(--rule)}
.claim:has(+ h2.sec){border-bottom:0}
.dot.st{stroke:none}
blockquote{margin:0 0 8px;font-style:italic;font-size:19px}
.data{margin:0;font-size:17px}
.verdict{font-family:var(--sans);font-style:normal;font-size:11.5px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;padding:2px 7px;border-radius:3px;margin-right:6px;border:1px solid currentColor}
.v-ok{color:light-dark(#0a7c5e,#2fc39a)}.v-part{color:light-dark(#a3530f,#e79a52)}.v-na{color:var(--ink2)}
ol.watch{list-style:none;padding:0;margin:10px 0 0}
ol.watch li{display:grid;grid-template-columns:190px 1fr;column-gap:16px;padding:12px 0;border-bottom:1px solid var(--rule)}
.wdate{font-family:var(--sans);font-size:14px;font-weight:700;grid-row:span 2}
.wwhat{font-family:var(--sans);font-weight:600;font-size:16px}
.wwhy{font-size:16px;color:var(--ink2)}
.wwhy a{padding-block:4px}
footer{max-width:920px;margin:48px auto 0;padding-top:12px;border-top:1px solid var(--rule);font-family:var(--sans);font-size:12px;color:var(--ink2)}
.seg{display:inline-flex;border:1px solid var(--axis);border-radius:6px;overflow:hidden;margin:8px 0 2px}
.seg button{font-family:var(--sans);font-size:13px;background:none;color:var(--ink2);border:0;padding:5px 12px;cursor:pointer}
.seg button+button{border-left:1px solid var(--axis)}
.seg button[aria-pressed=true]{background:var(--ink);color:var(--bg);font-weight:600}
.seg button:focus-visible{outline-offset:-3px}
.view .fsub{margin-top:8px}
.srchead{font-weight:700;text-transform:uppercase;letter-spacing:.06em;font-size:11px;margin-bottom:6px;color:var(--ink)}
details.src{margin:0 0 2px}details.src summary{cursor:pointer;color:var(--ink2);list-style:none;padding:3px 0;min-height:24px}
details.src summary::-webkit-details-marker{display:none}
details.src summary::before{content:"+ ";font-weight:700;color:var(--link)}
details.src[open] summary::before{content:"− "}
details.src p{margin:4px 0 8px;color:var(--ink)}
details.src p a,.sb td a{padding-block:5px}
h2.sub{font-family:var(--sans);font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;margin:30px 0 6px}
ul.findings{margin:6px 0;padding-left:22px}ul.findings li{margin:0 0 8px}
h2.sub.exec{margin-top:0}
.sbwrap{overflow-x:auto;margin:8px 0 6px}
table.sb{border-collapse:collapse;width:100%;font-family:var(--sans);font-size:14px;line-height:1.35}
.sb th,.sb td{text-align:left;vertical-align:top;padding:8px 12px 8px 0;border-bottom:1px solid var(--rule)}
.sb thead th{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--ink2);font-weight:700}
.sb tbody th{font-weight:600}
.sb td.sv{font-family:var(--num);font-variant-numeric:tabular-nums;font-weight:600;font-size:17px;white-space:nowrap}
.trend{font-family:var(--num);font-variant-numeric:tabular-nums}
.tcap{font-family:var(--sans);font-size:13px;line-height:1.3;color:var(--ink2);margin-bottom:4px}
dl.rp{display:grid;grid-template-columns:max-content max-content;margin:0;font-size:13px;line-height:1.35}
.rpr{display:contents}
.rp dt,.rp dd{margin:0;padding:4px 0;border-top:1px solid var(--rule)}
.rp dt{font-family:var(--sans);color:var(--ink2);padding-right:28px}
.rp dd{text-align:right;font-weight:500;font-variant-numeric:tabular-nums}
.rpr.last dt{color:var(--ink);font-weight:600}.rpr.last dd{font-weight:700}
.rpr.yago dt,.rpr.yago dd{padding-bottom:6px}
.rpr.yago+.rpr dt,.rpr.yago+.rpr dd{border-top:3px double var(--rule);padding-top:6px}
.rpr.last dt,.rpr.last dd{border-bottom:1px solid var(--rule)}
.strip{font-family:var(--sans);font-size:15px;margin:8px 0 0}
.strip a{padding-block:4px}
h3.claimsrc{max-width:920px;margin:24px auto 0;font-family:var(--sans);font-size:15px}
h3.secsub{max-width:920px;margin:40px auto 0;font-family:var(--sans);font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;color:var(--ink2);border-top:1px solid var(--rule);padding-top:8px;scroll-margin-top:12px}
h3.secsub+.row figure:first-child{margin-top:12px}
table.fc{border-collapse:collapse;width:100%;font-family:var(--sans);font-size:14px;margin:10px 0 12px}
.fc th,.fc td{text-align:left;padding:7px 12px 7px 0;border-bottom:1px solid var(--rule);vertical-align:top}
.fc thead th{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--ink2)}
.fnow{font-family:var(--num);font-weight:600;font-size:16px}.fwas{color:var(--ink2);font-size:13px}
ul.working{margin:6px 0;padding-left:20px;font-size:17px}ul.working li{margin:0 0 8px}
button.term{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;cursor:pointer;text-align:inherit;
 text-decoration:underline dotted;text-decoration-color:var(--link);text-decoration-thickness:1.5px;text-underline-offset:3px;-webkit-tap-highlight-color:transparent}
button.term:hover,button.term[aria-expanded=true]{color:var(--link)}
.fsub button.term{padding-block:2px;margin-block:-2px}
button.term:focus-visible{outline:2px solid var(--link);outline-offset:2px;border-radius:2px}
/* definition pop up: a card placed under its term that scrolls with the page */
.gpop{display:none;position:absolute;inset:auto;margin:0;z-index:20;max-width:min(340px,calc(100vw - 24px));padding:12px 44px 12px 14px;
 border:1px solid var(--axis);border-radius:8px;background:var(--sheet);color:var(--ink);font-family:var(--sans);font-size:15px;
 line-height:1.45;box-shadow:0 6px 24px rgba(0,0,0,.18);text-align:left}
.gpop.open{display:block}
.gpop:popover-open{display:block}
.gterm{font-weight:700;margin-bottom:4px}.gpop p{margin:0 0 8px}.gpop a{font-size:12.5px}
.gclose{position:absolute;top:2px;right:2px;width:40px;height:40px;display:grid;place-items:center;border:0;border-radius:50%;background:none;
 color:var(--ink2);font:400 22px/1 var(--sans);cursor:pointer}
.gclose:hover{color:var(--ink);background:var(--rule)}
#tip .ts{display:block;font-size:11px;color:var(--ink2);margin-top:2px}
#tip{position:fixed;left:0;top:0;pointer-events:none;background:var(--bg);color:var(--ink);border:1px solid var(--axis);border-radius:4px;padding:5px 8px;font-family:var(--sans);font-size:13px;box-shadow:0 2px 8px rgba(0,0,0,.12);opacity:0;z-index:9;max-width:calc(100vw - 16px)}

/* ---------- 520 to 899: one column (as before) */
@media (max-width:899.98px){
 .cite:empty{display:none}
 h1{font-size:34px}h2.q{font-size:28px}body{font-size:18px}
 ol.watch li{grid-template-columns:1fr}.wdate{grid-row:auto}}

/* ---------- scoreboard as cards below 720 */
/* Indicator cards at every width: each card shows its recent periods as a short table */
@media all{
 .sbwrap{overflow:visible;margin:4px 0 6px}
 table.sb,.sb tbody{display:block;width:100%}
 .sb thead{position:absolute;width:1px;height:1px;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
 .sb tr{display:grid;grid-template-columns:minmax(0,1fr);grid-template-areas:"name" "val" "per" "cmp" "spark" "src";
  align-items:baseline;align-content:start;column-gap:10px;padding:14px 0 6px;border-bottom:1px solid var(--rule)}
 .sb th,.sb td{padding:0;border:0}
 .sb tbody th{grid-area:name;font-size:18px;line-height:1.3;font-weight:600;align-self:center}
 .sb td.sp{grid-area:spark;min-width:0;margin-top:12px}
 .sb td.sp:empty{display:none}
 .sb .tcap{font-size:14px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;margin:0 0 4px;color:var(--ink2)}
 .sb dl.rp{font-size:17px;grid-template-columns:minmax(0,1fr) max-content}
 .sb td.sv{grid-area:val;font-size:26px;line-height:1.25;margin-top:4px}
 .sb td:nth-of-type(2){grid-area:per;font-size:14px;color:var(--ink2);margin-top:2px}
 .sb td:nth-of-type(3){grid-area:cmp;font-size:15px;line-height:1.4;margin-top:2px}
 .sb td:nth-of-type(5){grid-area:src;font-size:14px}
 .sb td:nth-of-type(5) a{display:inline-flex;align-items:center;min-height:44px}

}

@media (min-width:640px){
 .sb tbody{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:28px}
}

/* ---------- phones: below 520 */
@media (max-width:519.98px){
 body{font-size:17px;line-height:1.6;padding:0 16px 48px}
 .mast{padding:24px 0 14px}
 .kicker{font-size:12px}
 h1{font-size:32px;line-height:1.1}
 .lead{padding-top:22px}
 .qlab{font-size:12px}
 h2.q{font-size:26px;line-height:1.2;margin:6px 0 12px}
 .answer{font-size:19px;line-height:1.5;margin-bottom:10px}
 h2.sec{margin:44px auto 4px}
 h2.sub{margin:26px 0 6px}
 .intro{font-size:16px;line-height:1.5}
 ul.findings{padding-left:20px}ul.findings li{margin:0 0 12px}
 /* side citations: a compact block after the text */
 .cite{font-size:14px;line-height:1.4}
 .srchead{font-size:12px;margin-bottom:2px}
 details.src{margin:0}
 details.src summary{display:flex;align-items:baseline;min-height:36px;padding:8px 0 4px;line-height:1.3}
 details.src summary::before{flex:none;width:1.1em}
 details.src p{margin:0 0 8px 1.1em;font-size:14px}
 details.src p a{padding-block:4px}
 /* figures */
 figure{margin:18px 0 12px}
 .ftitle{font-size:18px;line-height:1.3}
 .fsub{font-size:14px;line-height:1.45}
 .legend{font-size:14px}
 .seg{display:flex;width:100%;margin:10px 0 4px}
 .seg button{flex:1 1 0;min-height:44px;padding:6px 10px;font-size:15px;line-height:1.2}
 svg.chart-d{display:none}
 svg.chart-m{display:block;max-width:420px}
 .lg-m{display:flex}
 .legend+.lg-m{margin-top:-2px}
 svg text{font-size:13px}
 .bandlab{font-size:13px}
 text.endlab,text.vallab{font-size:14px}
 text.barlab{font-size:14px}
 text.barlab.m{text-anchor:start}
 text.barlab.m{paint-order:stroke;stroke:var(--bg);stroke-width:3px;stroke-linejoin:round}
 .sm{grid-template-columns:minmax(0,1fr);gap:6px}
 .smt{font-size:14px;margin:10px 0 0}
 /* Data tables */
 details.tbl{font-size:15px;margin-top:4px}
 details.tbl summary{min-height:44px;width:auto}
 details.tbl table{width:100%;font-size:15px;margin-top:2px}
 details.tbl th{font-size:13px;line-height:1.3;overflow-wrap:anywhere;hyphens:auto}
 details.tbl th,details.tbl td{padding:8px 10px 8px 0}
 details.tbl :is(th,td):last-child{padding-right:0}
 /* claims */
 .claim{padding:14px 0}
 blockquote{font-size:18px;line-height:1.5}
 .data{font-size:16px;line-height:1.55}
 .verdict{display:block;width:fit-content;margin:0 0 6px;font-size:12px;padding:3px 8px}
 h3.claimsrc{font-size:15px;line-height:1.35;margin-top:22px}
 /* watch list */
 ol.watch li{padding:14px 0;row-gap:2px}
 .wdate{font-size:14px}
 .wwhat{font-size:17px;line-height:1.3}
 .wwhy{font-size:16px;line-height:1.5}
 /* Treasury forecasts: label row, then the two years side by side */
 table.fc,.fc thead,.fc tbody{display:block}
 .fc tr{display:grid;grid-template-columns:1fr 1fr;column-gap:12px;padding:10px 0;border-bottom:1px solid var(--rule)}
 .fc th,.fc td{padding:0;border:0}
 .fc tr>:first-child{grid-column:1/-1;margin-bottom:4px}
 .fc thead tr{padding:0 0 8px}
 .fc thead th{font-size:12px}
 .fc tbody td:first-child{font-size:15px;font-weight:600;line-height:1.35}
 .fnow{font-size:20px}.fwas{display:block;font-size:14px;line-height:1.35}
 ul.working{font-size:16px;line-height:1.55}
 footer{font-size:13px}
 .gpop{font-size:16px;line-height:1.5;padding:14px 48px 14px 16px}
 .gterm{font-size:18px;line-height:1.3;margin:0 48px 8px 0}
 .gpop p{margin:0 0 10px}
 .gpop a{font-size:15px;display:inline-block;padding:6px 0}
 .gclose{top:8px;right:8px;width:44px;height:44px;font-size:26px}
 #tip{font-size:14px;padding:6px 10px}
 #tip .ts{font-size:12px}
}
/* ---------- small phones: below 360 */
@media (max-width:359.98px){
 h1{font-size:28px}
 h2.q{font-size:24px}
 .answer{font-size:18px}
 .ftitle{font-size:17px}
 .sb td.sv{font-size:24px}
 .seg button{font-size:14px;padding:6px 8px}
}

/* Section pages: a sticky menu of sections, one section shown at a time (all shown without script and in print) */
nav.tabs{position:-webkit-sticky;position:sticky;top:0;z-index:15;background:var(--bg);max-width:920px;margin:0 auto;border-bottom:1px solid var(--rule)}
.tabsin{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none;overscroll-behavior-x:contain}
.tabsin::-webkit-scrollbar{display:none}
nav.tabs a{flex:none;display:flex;align-items:center;min-height:48px;padding:0 12px;margin-bottom:-1px;font-family:var(--sans);font-size:15px;font-weight:600;color:var(--ink2);text-decoration:none;white-space:nowrap;border-bottom:3px solid transparent}
nav.tabs a:first-child{padding-left:0}
nav.tabs a:hover{color:var(--ink)}
nav.tabs a[aria-current=page]{color:var(--ink);border-bottom-color:var(--ink)}
nav.tabs a:focus-visible{outline:2px solid var(--link);outline-offset:-3px}
.tabbed section.panel[hidden]{display:none}
h2.sec,h3.secsub,h3.claimsrc,figure,.claim,section.panel{scroll-margin-top:64px}
p.lede{font-size:21px;line-height:1.5;margin:8px 0 6px}
.pn{max-width:920px;margin:48px auto 0;padding-top:14px;border-top:1px solid var(--ink);display:flex;gap:16px;font-family:var(--sans)}
html:not(.tabbed) .pn{display:none}
.pn a{display:flex;flex-direction:column;justify-content:flex-start;gap:3px;min-height:48px;max-width:48%;color:var(--ink);text-decoration:none;font-size:16px;font-weight:600;line-height:1.3}
.pn a span{font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--ink2)}
.pn a:hover{color:var(--link)}
.pn .next{margin-left:auto;text-align:right}
.tabbed section.panel>h2.sec:first-child{margin-top:22px;border-top:0;padding-top:0}
section.panel h2[tabindex]:focus:not(:focus-visible){outline:none}
.pn a:only-child{max-width:100%}
.tabsmore{display:none}
@media (hover:none){nav.tabs a:hover{color:var(--ink2)}nav.tabs a[aria-current=page]:hover{color:var(--ink)}}
@media (min-width:920px){.tabsin{padding-left:18px}h2.sec{max-width:884px}}
@media (max-width:919.98px){nav.tabs{margin:0 -20px}.tabsin{padding:0 20px;scroll-padding-inline:20px;--fl:0px;--fr:64px;-webkit-mask-image:linear-gradient(90deg,transparent,#000 var(--fl),#000 calc(100% - var(--fr)),transparent);mask-image:linear-gradient(90deg,transparent,#000 var(--fl),#000 calc(100% - var(--fr)),transparent)}
 nav.tabs a:last-child{margin-right:24px}nav.tabs.scrolled .tabsin{--fl:28px}nav.tabs.atend .tabsin{--fr:0px}
 .tabsmore{display:flex;align-items:center;justify-content:center;position:absolute;top:0;right:0;width:44px;height:47px;padding:0 0 3px;border:0;background:linear-gradient(90deg,transparent,var(--bg) 45%);color:var(--ink);font:600 24px/1 var(--sans);cursor:pointer}
 nav.tabs.atend .tabsmore{display:none}}
@media (max-width:519.98px){p.lede{font-size:19px}.pn a{font-size:15px}nav.tabs{margin:0 -16px}.tabsin{padding:0 16px;scroll-padding-inline:16px}}
@media print{.tabbed section.panel[hidden]{display:block}nav.tabs,.pn{display:none}}
    """

    # Section tabs, hover and touch readouts, view toggles, definitions (a bottom sheet on phones)
    TABS_JS = '\n// Section pages. Without this script every section shows, one after another\n(function(){var d=document,de=d.documentElement,nav=d.querySelector(\'nav.tabs\');if(!nav||!(\'hidden\' in de))return;\nvar bar=nav.querySelector(\'.tabsin\'),mast=d.querySelector(\'.mast\'),panels=[].slice.call(d.querySelectorAll(\'section.panel\')),links=[].slice.call(nav.querySelectorAll(\'a\'));\nde.classList.add(\'tabbed\');\nvar more=d.createElement(\'button\');more.type=\'button\';more.className=\'tabsmore\';more.tabIndex=-1;more.setAttribute(\'aria-hidden\',\'true\');more.textContent=\'\\u203a\';nav.appendChild(more);\nmore.addEventListener(\'click\',function(){bar.scrollBy({left:bar.clientWidth*0.7,behavior:\'smooth\'})});\nfunction edges(){nav.classList.toggle(\'scrolled\',bar.scrollLeft>2);nav.classList.toggle(\'atend\',bar.scrollLeft+bar.clientWidth>=bar.scrollWidth-2)}\nbar.addEventListener(\'scroll\',edges,{passive:true});addEventListener(\'resize\',edges);\nfunction panelOf(el){while(el&&!(el.classList&&el.classList.contains(\'panel\')))el=el.parentNode;return el}\nfunction show(p){panels.forEach(function(x){x.hidden=x!==p});\n links.forEach(function(a){if(a.getAttribute(\'href\')!==\'#\'+p.id){a.removeAttribute(\'aria-current\');return}\n  a.setAttribute(\'aria-current\',\'page\');var l=a.offsetLeft-bar.offsetLeft,r=l+a.offsetWidth;\n  if(l<bar.scrollLeft+20||r>bar.scrollLeft+bar.clientWidth-40)bar.scrollLeft=Math.max(0,l-(bar.clientWidth-a.offsetWidth)/2)});edges()}\nfunction route(moved){var id=decodeURIComponent(location.hash.slice(1)),t=id?d.getElementById(id):null,p=t?panelOf(t):null;\n if(t&&!p)return;p=p||panels[0];show(p);\n if(moved&&!(t&&t!==p)){var h=p.querySelector(\'h2\');if(h){h.setAttribute(\'tabindex\',\'-1\');h.focus({preventScroll:true})}}\n if(t&&t!==p){t.scrollIntoView();return}\n if(moved){var top=p.getBoundingClientRect().top+scrollY-nav.offsetHeight-16;if(scrollY>top)scrollTo(0,top)}}\nd.addEventListener(\'click\',function(e){var a=e.target.closest&&e.target.closest(\'a[href^="#"]\');if(!a||e.metaKey||e.ctrlKey||e.shiftKey)return;\n var t=d.getElementById(decodeURIComponent(a.getAttribute(\'href\').slice(1)));if(!t||!t.classList.contains(\'panel\'))return;\n e.preventDefault();if(location.hash!==\'#\'+t.id)history.pushState(null,\'\',\'#\'+t.id);route(true)});\naddEventListener(\'popstate\',function(){route(true)});addEventListener(\'hashchange\',function(){route(true)});\nroute(false)})();\n'
    JS = """{
const PHONE=typeof matchMedia==='function'?matchMedia('(max-width:519.98px)'):{matches:false};
const touch=e=>e.pointerType==='touch'||e.pointerType==='pen';
const on=(t,f,o)=>{if(typeof addEventListener==='function')addEventListener(t,f,o);};
// Chart readouts. Mouse: follows the pointer, as before. Touch and pen: tap or drag sideways across a chart;
// the readout is pinned above the chart (never under the finger) and stays until a tap elsewhere, a scroll or a view change.
const tip=document.getElementById('tip');
let owner=null,lit=null;
function fill(t,src){tip.textContent=t;if(src){const s=document.createElement('span');s.className='ts';s.textContent=src;tip.appendChild(s);}}
function mark(svg,el){
 const xh=svg.querySelector('.xh');
 if(xh&&el.dataset.x){xh.setAttribute('x1',el.dataset.x);xh.setAttribute('x2',el.dataset.x);xh.style.opacity=1;}
 if(lit){lit.classList.remove('on');lit=null;}
 if(el.dataset.i!==undefined){const b=svg.querySelector('.bar[data-i="'+el.dataset.i+'"]');if(b){b.classList.add('on');svg.classList.add('has-on');lit=b;}}
 owner=svg;}
function unmark(svg){const xh=svg.querySelector('.xh');if(xh)xh.style.opacity=0;svg.classList.remove('has-on');if(lit){lit.classList.remove('on');lit=null;}}
function hide(){tip.style.opacity=0;if(owner){unmark(owner);owner=null;}}
function atPointer(e,svg,el,src){fill(el.dataset.tip,src);tip.style.opacity=1;
 const x=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=Math.max(8,x)+'px';tip.style.top=Math.max(8,e.clientY-tip.offsetHeight-10)+'px';mark(svg,el);}
function pinned(svg,el,src){fill(el.dataset.tip,src);tip.style.opacity=1;
 const r=svg.getBoundingClientRect(),vb=svg.viewBox.baseVal,er=el.getBoundingClientRect();
 const cx=el.dataset.x?r.left+(+el.dataset.x)*r.width/vb.width:er.left+er.width/2;
 const w=tip.offsetWidth,h=tip.offsetHeight;
 tip.style.left=Math.max(8,Math.min(cx-w/2,innerWidth-w-8))+'px';
 tip.style.top=Math.max(8,r.top-h-6)+'px';mark(svg,el);}
document.querySelectorAll('svg.chart').forEach(svg=>{
 const fig=svg.closest('figure');const src=fig?fig.dataset.src:'';
 svg.querySelectorAll('[data-tip]').forEach(el=>{
  el.addEventListener('pointermove',e=>{if(!touch(e))atPointer(e,svg,el,src);});
  el.addEventListener('pointerleave',e=>{if(!touch(e))hide();});
  el.addEventListener('pointerdown',e=>{if(!touch(e))return;
   if(el.hasPointerCapture&&el.hasPointerCapture(e.pointerId))el.releasePointerCapture(e.pointerId);pinned(svg,el,src);});
  el.addEventListener('pointerenter',e=>{if(touch(e)&&e.buttons)pinned(svg,el,src);});
 });
 svg.addEventListener('pointercancel',()=>hide());
});
document.addEventListener('pointerdown',e=>{if(touch(e)&&owner&&!(e.target.closest&&e.target.closest('svg.chart [data-tip]')))hide();},true);
on('scroll',()=>{if(owner)hide();},{passive:true});
document.querySelectorAll('figure .seg').forEach(seg=>{
 const fig=seg.closest('figure');
 seg.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{
  seg.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'));
  fig.querySelectorAll('.view').forEach(v=>{v.hidden=v.dataset.v!==b.dataset.v;});
  hide();
 }));
});
// Definitions: each term button opens its popover. Native popovers handle Esc and tapping outside.
// Browsers without the Popover API get the same behaviour from the fallback below.
// The pop up is placed in page coordinates under its term (above it when there is no room below), so it scrolls with the text.
const NATIVE=typeof HTMLElement!=='undefined'&&Object.prototype.hasOwnProperty.call(HTMLElement.prototype,'popover');
const terms=document.querySelectorAll('button.term');
let openPop=null;
function place(b,p){
 const r=b.getBoundingClientRect(),w=p.offsetWidth,h=p.offsetHeight,vw=document.documentElement.clientWidth;
 const x=Math.max(12,Math.min(r.left,vw-w-12));let y=r.bottom+8,shift=0;
 if(y+h>innerHeight-12){if(r.top-h-8>=12)y=r.top-h-8;else shift=Math.min(y+h-(innerHeight-12),r.top-12);}
 p.style.left=(x+scrollX)+'px';p.style.top=(y+scrollY)+'px';
 // with no room above or below, scroll just enough to show the whole definition and keep the term in view
 if(shift>0)scrollBy({top:shift,behavior:'instant'});}
function sync(p,open){terms.forEach(t=>{if(t.getAttribute('aria-controls')===p.id)t.setAttribute('aria-expanded',open?'true':'false');});}
function shut(p){p.classList.remove('open');sync(p,false);if(openPop===p)openPop=null;}
terms.forEach(b=>{
 const p=document.getElementById(b.getAttribute('aria-controls'));if(!p)return;
 if(NATIVE){
  b.addEventListener('click',()=>{p._from=b;});
  if(!p._wired){p._wired=true;p.addEventListener('toggle',e=>{const o=e.newState==='open';sync(p,o);if(o){hide();if(p._from)place(p._from,p);}});}
 }else{
  b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();
   const was=p.classList.contains('open');if(openPop&&openPop!==p)shut(openPop);
   if(was){shut(p);return;}p.classList.add('open');p._from=b;openPop=p;sync(p,true);hide();place(b,p);});
 }
});
if(!NATIVE){
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&openPop){const p=openPop;shut(p);if(p._from)p._from.focus();}});
 // the close button has popovertarget, which only native popovers act on; here it shuts the open definition
 document.addEventListener('click',e=>{if(!openPop)return;const c=e.target.closest&&e.target.closest('.gclose');
  if(c||!openPop.contains(e.target)){const p=openPop;shut(p);if(c&&p._from)p._from.focus();}});
}
// keep an open pop up in place when the phone rotates or the window is resized
on('resize',()=>{const p=NATIVE?document.querySelector('.gpop:popover-open'):openPop;if(p&&p._from)place(p._from,p);});
    }"""

    DESCRIPTION = ("December 2026 edition of an Australian macroeconomic report built from official ABS, RBA, Treasury and BIS data, "
              "covering wages growth against inflation, with key indicators and sections on prices, jobs, wages, growth "
              "and Treasury's forecasts, borrowing and credit, and trade, the current account and the dollar. Claims from the RBA and "
              "Treasury are checked against the data, and every technical term opens a short official definition.")

    page = f"""<!DOCTYPE html>
    <html lang="en-AU">
    <head>
    <meta charset="utf-8">
    <title>Australian Macroeconomic Report, December 2026</title>
    <meta name="description" content="{esc(DESCRIPTION)}">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Libre+Franklin:wght@400;600;700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
    <style>{CSS}</style>
    </head>
    <body>
    {body}
    <div id="tip" role="presentation"></div>
    <script>{JS}</script>
    <script>{TABS_JS}</script>
    </body>
    </html>
    """

    ctx = dict(locals())
    ctx.update(SECTION_VALUES)
    return page, ctx

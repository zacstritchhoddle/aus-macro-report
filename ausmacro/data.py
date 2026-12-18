"""Named indicators built from the fetched source files in data/.

Every value, label, period and date the report uses comes from here, and everything here comes from data/*.json,
which ausmacro.fetch writes from the publishers' own APIs, tables, feeds and pages.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import PROJECT_ROOT, registry
from .sources import abs_api

DATA_ROOT = PROJECT_ROOT / "data"


@dataclass
class Series:
    """One indicator: {period: value} in period order, with what the values measure.

    unit is "%" for rates and percentage changes, "$m" for millions of dollars, "000" for thousands of people,
    "index" for index numbers and "rate" for exchange rates. change says how to compare two periods:
    "pp" (percentage points), "pct" (per cent) or "abs" (the plain difference).
    """

    key: str
    name: str
    values: dict[str, float]
    unit: str
    basis: str
    source: str
    change: str = "pp"
    decimals: int = 1

    @property
    def periods(self) -> list[str]:
        return list(self.values)

    @property
    def latest(self) -> str:
        return self.periods[-1]

    @property
    def last(self) -> float:
        return self.values[self.latest]

    @property
    def previous(self) -> str | None:
        return self.periods[-2] if len(self.values) > 1 else None

    def year_ago(self, period: str | None = None) -> str | None:
        return shift(period or self.latest, -1, years=True) if shift(period or self.latest, -1, years=True) in self.values else None

    def diff(self, a: str, b: str) -> float:
        """Change from period a to period b, in the series' own change unit."""
        x, y = self.values[a], self.values[b]
        return (y / x - 1) * 100 if self.change == "pct" else y - x

    def rounded(self, v: float) -> float:
        return round(v, self.decimals)

    def changes(self) -> list[float]:
        p = self.periods
        return [self.diff(a, b) for a, b in zip(p, p[1:])]

    def typical_change(self) -> float:
        """The median size of the 20 period to period changes before the latest, the yardstick for calling a change
        large or small. The median keeps one extreme period, such as a lockdown quarter, from setting the scale. A
        series that is mostly unchanged, such as the cash rate, is measured by the changes it did make."""
        ch = self.changes()
        ch = sorted(abs(c) for c in (ch[-21:-1] if len(ch) > 1 else ch))
        if ch and ch[len(ch) // 2] == 0:
            ch = [c for c in ch if c] or ch
        if not ch:
            return 0.0
        mid = len(ch) // 2
        return ch[mid] if len(ch) % 2 else (ch[mid - 1] + ch[mid]) / 2

    def window(self, start: str) -> "Series":
        return Series(self.key, self.name, {k: v for k, v in self.values.items() if k >= start}, self.unit,
                      self.basis, self.source, self.change, self.decimals)


def freq(period: str) -> str:
    if "-Q" in period:
        return "Q"
    return "M" if len(period) == 7 else "D"


def shift(period: str, n: int, years: bool = False) -> str:
    """The period n steps (or n years) before or after a monthly or quarterly period."""
    if "-Q" in period:
        y, q = int(period[:4]), int(period[-1])
        i = y * 4 + q - 1 + (n * 4 if years else n)
        return f"{i // 4}-Q{i % 4 + 1}"
    y, m = int(period[:4]), int(period[5:7])
    i = y * 12 + m - 1 + (n * 12 if years else n)
    return f"{i // 12}-{i % 12 + 1:02d}"


def growth(values: dict[str, float], lag: int) -> dict[str, float]:
    """Percentage change over lag periods."""
    keys = list(values)
    return {k: (values[k] / values[keys[i - lag]] - 1) * 100 for i, k in enumerate(keys) if i >= lag
            and shift(keys[i - lag], lag) == k}


def month_end(values: dict[str, float]) -> dict[str, float]:
    """Daily or end-of-month observations keyed by ISO date, as {YYYY-MM: last value in the month}."""
    out: dict[str, float] = {}
    for d in sorted(values):
        out[d[:7]] = values[d]
    return out


def step_series(changes: list[list], months: list[str]) -> dict[str, float]:
    """A level that changes on given dates, read at the end of each month."""
    out = {}
    for m in months:
        end = (dt.date(int(m[:4]), int(m[5:]), 28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        levels = [lvl for d, _, lvl in changes if d <= end.isoformat()]
        if levels:
            out[m] = levels[-1]
    return out


@dataclass
class Release:
    """A publication's latest release, as its own page states it."""

    source: str
    title: str
    url: str
    period: str
    reference_period: str
    release_date: str | None
    next_release_date: str | None
    next_release_title: str | None
    methodology_url: str | None
    key_statistics: list[str] = field(default_factory=list)
    commentary: list[dict] = field(default_factory=list)


@dataclass
class Data:
    raw: dict[str, object]
    manifest: dict[str, dict]
    registry: dict[str, registry.Source]
    series: dict[str, Series] = field(default_factory=dict)
    labels: dict[str, dict[str, dict[str, str]]] = field(default_factory=dict)
    releases: dict[str, Release] = field(default_factory=dict)

    def __getitem__(self, key: str) -> Series:
        return self.series[key]

    def url(self, source: str) -> str:
        return self.registry[source].url

    def title(self, source: str) -> str:
        return self.registry[source].title

    def publisher(self, source: str) -> str:
        return self.registry[source].publisher

    def label(self, source: str, column: str, code: str) -> str:
        return self.labels[source][column][code]

    def read_url(self, source: str) -> str:
        """The address the data were last read from."""
        reads = self.manifest.get(source, {}).get("reads") or []
        return reads[-1]["url"] if reads else self.url(source)

    def retrieved(self, source: str) -> str | None:
        return self.manifest.get(source, {}).get("retrieved_at")


def _abs(data: Data, source: str) -> list[dict[str, str]]:
    content = data.raw[source]
    data.labels[source] = content["labels"]
    return content["rows"]


def _add(data: Data, s: Series) -> None:
    if not s.values:
        raise KeyError(f"{s.key}: no observations")
    data.series[s.key] = s


def load(root: Path = DATA_ROOT) -> Data:
    reg = registry.load()
    raw = {p.stem: json.loads(p.read_text()) for p in sorted(root.glob("*.json")) if p.stem != "manifest"}
    manifest = json.loads((root / "manifest.json").read_text()) if (root / "manifest.json").exists() else {}
    d = Data(raw=raw, manifest=manifest, registry=reg)
    for sid, src in reg.items():
        if src.kind == "abs_release" and sid in raw:
            r = raw[sid]
            d.releases[sid] = Release(sid, r["title"], r["url"], r["period"], r["reference_period"],
                                      r.get("release_date"), r.get("next_release_date"), r.get("next_release_title"),
                                      r.get("methodology_url"), r.get("key_statistics") or [],
                                      r.get("commentary") or [])
    _cpi(d)
    _labour(d)
    _wages(d)
    _national_accounts(d)
    _external(d)
    _finance(d)
    _commodities(d)
    return d


def _cpi(d: Data) -> None:
    rows = _abs(d, "abs_cpi_monthly")
    lab = d.labels["abs_cpi_monthly"]
    basis = lab["TSEST"]["10"].lower()
    for code in sorted(lab["INDEX"]):
        _add(d, Series(f"cpi_m_{code}", lab["INDEX"][code], abs_api.series(rows, INDEX=code, REGION="50", TSEST="10"),
                       "%", f"year-ended % change, {basis}, monthly", "abs_cpi_monthly"))
    for region, name in lab["REGION"].items():
        if region != "50":
            _add(d, Series(f"cpi_region_{region}", name, abs_api.series(rows, INDEX="10001", REGION=region, TSEST="10"),
                           "%", f"year-ended % change, {basis}, monthly", "abs_cpi_monthly"))
    rows = _abs(d, "abs_cpi_monthly_sa")
    lab = d.labels["abs_cpi_monthly_sa"]
    for code, name in lab["INDEX"].items():
        _add(d, Series(f"cpi_m_{code}", name, abs_api.series(rows, INDEX=code),
                       "%", f"year-ended % change, {lab['TSEST']['20'].lower()}, monthly", "abs_cpi_monthly_sa"))
    rows = _abs(d, "abs_cpi_quarterly")
    lab = d.labels["abs_cpi_quarterly"]
    for code, name in lab["INDEX"].items():
        _add(d, Series(f"cpi_q_{code}", name, abs_api.series(rows, INDEX=code),
                       "%", f"year-ended % change, {lab['TSEST']['20'].lower()}, quarterly", "abs_cpi_quarterly"))


LF_KEYS = {"M13": "unemployment_rate", "M12": "participation_rate", "M16": "employment_to_population",
           "M3": "employed", "M6": "unemployed"}


def _labour(d: Data) -> None:
    rows = _abs(d, "abs_labour_force")
    lab = d.labels["abs_labour_force"]
    basis = lab["TSEST"]["20"].lower()
    for code, key in LF_KEYS.items():
        values = abs_api.series(rows, MEASURE=code)
        unit, mult = abs_api.unit(rows, MEASURE=code)
        if unit == "PCT":
            _add(d, Series(key, lab["MEASURE"][code], values, "%", f"{basis}, monthly", "abs_labour_force", "pp"))
        else:
            _add(d, Series(key, lab["MEASURE"][code], {k: v * 10 ** mult for k, v in values.items()}, "persons",
                           f"{basis}, monthly", "abs_labour_force", "abs", 0))


def _wages(d: Data) -> None:
    rows = _abs(d, "abs_wpi")
    lab = d.labels["abs_wpi"]
    # The index is named as its release names it, and its measure (such as 'Total hourly rates of pay excluding
    # bonuses') goes in the basis.
    release = d.releases.get("abs_wpi_release")
    name = release.title.removesuffix(", Australia") if release else lab["INDEX"]["THRPEB"]
    wpi = Series("wpi", name, abs_api.series(rows, INDEX="THRPEB"), "%",
                 f"year-ended % change, {lab['INDEX']['THRPEB'].lower()}, {lab['TSEST']['20'].lower()}, quarterly",
                 "abs_wpi")
    _add(d, wpi)
    cpi = d["cpi_q_999901"].values
    real = {q: ((1 + w / 100) / (1 + cpi[q] / 100) - 1) * 100 for q, w in wpi.values.items() if q in cpi}
    _add(d, Series("real_wpi", f"Real {name}", real, "%",
                   "year-ended % change, Wage Price Index deflated by the CPI, seasonally adjusted, quarterly", "abs_wpi"))


def _national_accounts(d: Data) -> None:
    rows = _abs(d, "abs_national_accounts")
    lab = d.labels["abs_national_accounts"]
    sa = lab["TSEST"]["20"].lower()
    item = lab["DATA_ITEM"]
    gdp = abs_api.series(rows, MEASURE="M1", DATA_ITEM="GPM")
    gdppc = abs_api.series(rows, MEASURE="M1", DATA_ITEM="GPM_PCA")
    rnndi = abs_api.series(rows, MEASURE="M1", DATA_ITEM="NNDI_PCA")
    cvm = lab["MEASURE"]["M1"].lower()
    _add(d, Series("gdp_q", item["GPM"], growth(gdp, 1), "%", f"quarterly % change, {cvm}, {sa}", "abs_national_accounts"))
    _add(d, Series("gdp_y", item["GPM"], growth(gdp, 4), "%", f"year-ended % change, {cvm}, {sa}", "abs_national_accounts"))
    _add(d, Series("gdppc_y", item["GPM_PCA"], growth(gdppc, 4), "%", f"year-ended % change, {cvm}, {sa}", "abs_national_accounts"))
    _add(d, Series("gdppc_q", item["GPM_PCA"], growth(gdppc, 1), "%", f"quarterly % change, {cvm}, {sa}", "abs_national_accounts"))
    _add(d, Series("rnndipc_y", item["NNDI_PCA"], growth(rnndi, 4), "%", f"year-ended % change, {cvm}, {sa}", "abs_national_accounts"))
    pop = {q: ((1 + g / 100) / (1 + d["gdppc_y"].values[q] / 100) - 1) * 100 for q, g in d["gdp_y"].values.items()
           if q in d["gdppc_y"].values}
    _add(d, Series("population_y", "Population growth implied by GDP and GDP per capita", pop, "%",
                   "year-ended % change, derived", "abs_national_accounts"))
    _add(d, Series("saving_ratio", item["HSR"], abs_api.series(rows, MEASURE="M7", DATA_ITEM="HSR"), "%",
                   f"% of household disposable income, {sa}, quarterly", "abs_national_accounts"))
    tot = abs_api.series(rows, MEASURE="M5", DATA_ITEM="TTR")
    _add(d, Series("tot", item["TTR"], tot, "index", f"index, {sa}, quarterly", "abs_national_accounts", "pct"))
    hours = abs_api.series(rows, MEASURE="M5", DATA_ITEM="GPM_HRW")
    _add(d, Series("hours_q", item["GPM_HRW"], growth(hours, 1), "%", f"quarterly % change, {sa}", "abs_national_accounts"))
    rows = _abs(d, "abs_business_investment")
    lab = d.labels["abs_business_investment"]
    inv = abs_api.series(rows, DATA_ITEM="GFC_PBI")
    name = lab["DATA_ITEM"]["GFC_PBI"].split(" - ")[-1]
    _add(d, Series("business_investment_q", name, growth(inv, 1), "%", f"quarterly % change, {lab['MEASURE']['VCH'].lower()}, {sa}", "abs_business_investment"))
    _add(d, Series("business_investment_y", name, growth(inv, 4), "%", f"year-ended % change, {lab['MEASURE']['VCH'].lower()}, {sa}", "abs_business_investment"))


def places(values) -> int:
    """The most decimal places the publisher used in a series, so figures are shown as precisely as published."""
    return max((len(repr(float(v)).split(".")[1].rstrip("0")) for v in values), default=1) or 1


def monthly_average(daily: dict[str, float]) -> dict[str, float]:
    """Average of daily observations for each complete month. The month of the latest observation is left out."""
    months: dict[str, list[float]] = {}
    for day, v in daily.items():
        months.setdefault(day[:7], []).append(v)
    months.pop(max(daily)[:7], None)
    return {m: sum(v) / len(v) for m, v in sorted(months.items())}


def _external(d: Data) -> None:
    rows = _abs(d, "abs_goods_trade")
    lab = d.labels["abs_goods_trade"]
    unit, mult = abs_api.unit(rows, DATA_ITEM="170")
    _add(d, Series("goods_balance", lab["DATA_ITEM"]["170"], {k: v * 10 ** mult / 1e6 for k, v in abs_api.series(rows, DATA_ITEM="170").items()},
                   "$m", f"{lab['MEASURE']['M1'].lower()}, {lab['TSEST']['20'].lower()}, monthly", "abs_goods_trade", "abs", 0))
    rows = _abs(d, "abs_current_account")
    lab = d.labels["abs_current_account"]
    unit, mult = abs_api.unit(rows, DATA_ITEM="100")
    _add(d, Series("current_account", lab["DATA_ITEM"]["100"], {k: v * 10 ** mult / 1e6 for k, v in abs_api.series(rows, DATA_ITEM="100").items()},
                   "$m", f"{lab['MEASURE']['1'].lower()}, {lab['TSEST']['20'].lower()}, quarterly", "abs_current_account", "abs", 0))
    fx = d.raw["rba_exchange_rates"]
    _add(d, Series("aud_usd_daily", "Australian dollar in US dollars", fx["FXRUSD"]["observations"], "rate",
                   f"US$ per A$, {fx['FXRUSD']['type'].lower()}, daily", "rba_exchange_rates", "pct", 4))
    _add(d, Series("twi_daily", fx["FXRTWI"]["title"].split(" May")[0], fx["FXRTWI"]["observations"], "index",
                   f"index, {fx['FXRTWI']['type'].lower()}, daily", "rba_exchange_rates", "pct", 1))
    _add(d, Series("aud_usd", "Australian dollar in US dollars", monthly_average(fx["FXRUSD"]["observations"]), "rate",
                   "US$ per A$, monthly average of daily rates", "rba_exchange_rates", "pct", 2))


def _finance(d: Data) -> None:
    credit = d.raw["rba_credit"]
    for sid, key in (("DGFACH12", "credit_housing"), ("DGFACOH12", "credit_owner_occupier"),
                     ("DGFACIH12", "credit_investor"), ("DGFACBNW12", "credit_business"), ("DGFACNW12", "credit_total")):
        s = credit[sid]
        name = s["title"].removeprefix("Credit; ").split(";")[0]
        _add(d, Series(key, name, month_end(s["observations"]), "%",
                       f"12-month-ended % change, {s['type'].lower()}, monthly", "rba_credit"))
    rates = d.raw["rba_housing_rates"]
    for sid, key in (("FLRHOOTA", "mortgage_rate_outstanding"), ("FLRHOFTA", "mortgage_rate_new")):
        s = rates[sid]
        parts = [x.strip() for x in s["title"].split(";")]
        kind, occupier = parts[2], parts[3].lower()
        name = (f"Lending rate on new {occupier} housing loans{kind[len('New loans'):]}" if kind.startswith("New loans")
                else f"Lending rate on {kind.lower()} {occupier} housing loans")
        values = month_end(s["observations"])
        _add(d, Series(key, name, values, "%", f"{s['units'].lower()}, {s['type'].lower()}, monthly",
                       "rba_housing_rates", "pp", places(values.values())))
    rows = _abs(d, "abs_housing_lending")
    lab = d.labels["abs_housing_lending"]
    for code, key in (("TOT", "new_loans"), ("DV5167", "new_loans_owner_occupier"), ("DV5168", "new_loans_investor")):
        values = abs_api.series(rows, HOUSING_PURPOSE=code)
        name = "New housing loan commitments" + ("" if code == "TOT" else f", {lab['HOUSING_PURPOSE'][code].lower()}")
        _add(d, Series(key + "_q", name, growth(values, 1), "%",
                       f"quarterly % change in value, {lab['TSEST']['20'].lower()}", "abs_housing_lending"))
    cash = d.raw["rba_cash_rate"]
    changes = cash["changes"]
    first = changes[0][0][:7]
    last = cash["latest"]["effective_date"][:7]
    months, m = [], first
    while m <= last:
        months.append(m)
        m = shift(m, 1)
    _add(d, Series("cash_rate", "Cash rate target", step_series(changes, months), "%",
                   "end of month, per cent", "rba_cash_rate", "pp", 2))


ICP_ID = re.compile(r"GRCP([A-Z]{2}S?)(SDR|AD)")


def _icp_name(title: str) -> tuple[str, str]:
    """An RBA Index of Commodity Prices series title, such as 'Commodity prices – SDR', split into its name and the
    currency it is measured in."""
    m = re.match(r"(.*?)\s*[–\-;,]\s*(SDR|A\$|US\$)\s*$", title.strip())
    return (m.group(1), m.group(2)) if m else (title.strip(), "")


def _commodities(d: Data) -> None:
    """The RBA's Index of Commodity Prices and its subindices, as index levels and as monthly and annual changes,
    and the ABS's monthly exports of each commodity group. Left out when their sources have not been read."""
    for sid, s in (d.raw.get("rba_commodity_prices") or {}).items():
        m = ICP_ID.fullmatch(sid)
        if not m:
            continue
        name, currency = _icp_name(s["title"])
        group, cur = m.groups()
        label = f"{name}, {currency}" if currency else name
        terms = f"{currency} terms, " if currency else ""
        values = month_end(s["observations"])
        _add(d, Series(f"icp_{group}_{cur}", label, values, "index",
                       f"{s['units'].lower()}, {terms}monthly", "rba_commodity_prices", "pct", places(values.values())))
        for lag, word in ((1, "monthly"), (12, "year-ended")):
            _add(d, Series(f"icp_{'m' if lag == 1 else 'y'}_{group}_{cur}", label, growth(values, lag), "%",
                           f"{word} % change, {terms}monthly", "rba_commodity_prices"))
    if "abs_commodity_exports" in d.raw:
        rows = _abs(d, "abs_commodity_exports")
        lab = d.labels["abs_commodity_exports"]
        basis = f"{lab['MEASURE']['M1'].lower()}, {lab['TSEST']['20'].lower()}, monthly"
        for code in sorted(lab["DATA_ITEM"]):
            _, mult = abs_api.unit(rows, DATA_ITEM=code)
            values = {k: v * 10 ** mult / 1e6 for k, v in abs_api.series(rows, DATA_ITEM=code).items()}
            name = lab["DATA_ITEM"][code].split("; ", 1)[-1]
            _add(d, Series(f"exports_{code}", name, values, "$m", f"$ million, {basis}", "abs_commodity_exports", "pct", 0))
            _add(d, Series(f"exports_y_{code}", name, growth(values, 12), "%", f"year-ended % change, {basis}",
                           "abs_commodity_exports"))


def target_band(d: Data) -> tuple[float, float] | None:
    """The inflation target range as the RBA's latest statement, or failing that the Mid-Year Economic and Fiscal
    Outlook, words it."""
    texts = list(d.raw.get("rba_statement", {}).get("paragraphs", []))
    texts += d.raw.get("treasury_myefo", {}).get("sentences", [])
    for t in texts:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:–|-|to)\s*(\d+(?:\.\d+)?)\s*per\s*cent\s+(?:inflation\s+)?target", t)
        if m:
            return float(m.group(1)), float(m.group(2))
    return None

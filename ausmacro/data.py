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
from .fmt import MONTH as MONTH_NAMES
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
    # Notes on single periods, shown beside the period wherever it is printed: a month the publisher calls a
    # preliminary estimate, or a month that is not over yet.
    notes: dict[str, str] = field(default_factory=dict)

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
                      self.basis, self.source, self.change, self.decimals, dict(self.notes))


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
    """Percentage change over lag periods. The base is found by its period, not its position, so a period the
    publisher left out costs only the changes that need it, and no change spans the wrong number of periods."""
    bases = {k: shift(k, -lag) for k in values}
    return {k: (values[k] / values[base] - 1) * 100 for k, base in bases.items() if base in values}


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
    # (series key, period) pairs whose value is the figure the RBA's Index of Commodity Prices release states, in
    # place of the change calculated from the index levels
    stated: set[tuple[str, str]] = field(default_factory=set)
    # The changes calculated from the index levels that the release's figures replaced, kept so the release's own
    # sentences can still be tested against the levels.
    calculated: dict[tuple[str, str], float] = field(default_factory=dict)
    icp: "IcpRelease | None" = None

    def __getitem__(self, key: str) -> Series:
        return self.series[key]

    def url(self, source: str) -> str:
        return self.registry[source].url

    def title(self, source: str) -> str:
        return self.registry[source].title

    def short(self, source: str) -> str:
        """The source's name in a few words, for citations."""
        return self.registry[source].get("short") or self.title(source)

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

    def status(self, source: str) -> dict[str, str | None]:
        """How the latest attempt to read a source went, from the manifest: when it was last attempted
        (checked_at), when it was last read successfully (last_ok_at) and the error of the latest attempt
        (last_error, None when it succeeded). Keys the manifest does not hold are None."""
        m = self.manifest.get(source, {})
        return {k: m.get(k) for k in ("checked_at", "last_ok_at", "last_error")}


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
    # Named for the calculation, from the names of the two published series it is made from
    cpi_name = d["cpi_q_999901"].name.split(",")[0]
    _add(d, Series("real_wpi", f"{name} deflated by the {cpi_name}", real, "%",
                   f"year-ended % change, {lab['TSEST']['20'].lower()}, quarterly", "abs_wpi"))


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
                   f"{lab['MEASURE']['M7'].lower()}, {sa}, quarterly", "abs_national_accounts"))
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


def rba_name(s: dict) -> str:
    """An RBA statistical series' name: its description up to the first ';' ('AUD/USD Exchange Rate',
    'Australian Dollar Trade-weighted Index'), or its title when it has no description."""
    return (s.get("description") or s["title"]).split(";")[0].strip()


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
    usd, twi = fx["FXRUSD"], fx["FXRTWI"]
    _add(d, Series("aud_usd_daily", rba_name(usd), usd["observations"], "rate",
                   f"{usd['title']}, {usd['type'].lower()}, daily", "rba_exchange_rates", "pct", 4))
    _add(d, Series("twi_daily", rba_name(twi), twi["observations"], "index",
                   f"index, {twi['title'].removeprefix(rba_name(twi)).strip()}, {twi['type'].lower()}, daily",
                   "rba_exchange_rates", "pct", 1))
    _add(d, Series("aud_usd", rba_name(usd), monthly_average(usd["observations"]), "rate",
                   f"{usd['title']}, {usd['type'].lower()}, monthly average of daily rates", "rba_exchange_rates",
                   "pct", 2))


def _finance(d: Data) -> None:
    credit = d.raw["rba_credit"]
    for sid, key in (("DGFACH12", "credit_housing"), ("DGFACOH12", "credit_owner_occupier"),
                     ("DGFACIH12", "credit_investor"), ("DGFACBNW12", "credit_business"), ("DGFACNW12", "credit_total")):
        s = credit[sid]
        parts = [x.strip() for x in s["title"].split(";")]
        # 'Credit; Housing; 12-month ended growth' is housing credit, measured as 12-month ended growth
        _add(d, Series(key, parts[1], month_end(s["observations"]), "%",
                       f"{parts[-1]}, {s['type'].lower()}, monthly", "rba_credit"))
    rates = d.raw["rba_housing_rates"]
    for sid, key in (("FLRHOOTA", "mortgage_rate_outstanding"), ("FLRHOFTA", "mortgage_rate_new")):
        s = rates[sid]
        parts = [x.strip() for x in s["title"].split(";")]
        # The RBA's own title: 'Lending rates (housing credit, outstanding, owner-occupied, all loans, all institutions)'
        name = f"{parts[0]} ({', '.join(x[0].lower() + x[1:] for x in parts[1:])})"
        values = month_end(s["observations"])
        _add(d, Series(key, name, values, "%", f"{s['units'].lower()}, {s['type'].lower()}, monthly",
                       "rba_housing_rates", "pp", places(values.values())))
    rows = _abs(d, "abs_housing_lending")
    lab = d.labels["abs_housing_lending"]
    for code, key in (("TOT", "new_loans"), ("DV5167", "new_loans_owner_occupier"), ("DV5168", "new_loans_investor")):
        values = abs_api.series(rows, HOUSING_PURPOSE=code)
        first = next(r for r in rows if r["HOUSING_PURPOSE"] == code)
        # 'New loan commitments (value, total dwellings excluding refinancing)', with the purpose after it for a
        # purpose: the ABS's measure says the figure is the value of the commitments, not their number
        measure = lab["MEASURE"][first["MEASURE"]].lower()
        name = (f"{lab['DATA_ITEM'][first['DATA_ITEM']]} ({measure}, {lab['LOAN_PURPOSE'][first['LOAN_PURPOSE']].lower()}"
                + ("" if code == "TOT" else f", {lab['HOUSING_PURPOSE'][code].lower()}") + ")")
        _add(d, Series(key + "_q", name, growth(values, 1), "%",
                       f"quarterly % change in {measure}, {lab['TSEST']['20'].lower()}", "abs_housing_lending"))
    _cash_rate(d)


def _month_last_day(month: str) -> dt.date:
    y, m = int(month[:4]), int(month[5:7])
    return (dt.date(y, m, 28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def _day_words(day: str) -> str:
    """'2027-02-10' as '10 February'."""
    return f"{int(day[8:])} {MONTH_NAMES[int(day[5:7]) - 1]}"


def _f1_month_finished(end: str, published: str | None) -> bool:
    """Whether F1's observations, running to the day end, cover the whole of end's month. F1 has an observation for
    each business day, so the month is finished when end is its last weekday, or when F1 was published after the
    month ended (it then holds every day before its publication, so a month ending on a public holiday is finished
    too)."""
    last = _month_last_day(end[:7])
    while last.weekday() > 4:
        last -= dt.timedelta(days=1)
    return end >= last.isoformat() or bool(published and published > _month_last_day(end[:7]).isoformat())


def _cash_rate(d: Data) -> None:
    """The cash rate target at the end of each month. Months the RBA's daily table F1 covers take its last
    observation in the month, up to its latest date, and earlier months the level set by the decisions in force at
    the month's end. A month F1 has not finished is noted with the date its observations run to, and a month after
    F1's last month with the table it is taken from.

    The table of decisions is updated on the day of a decision and F1 a day or more later, so when a decision that
    changes the level takes effect after F1's last day, the months from F1's last month on take the level the
    decisions set at the month's end, and the month the change takes effect is noted with the day it is in force
    from."""
    cash = d.raw["rba_cash_rate"]
    changes = cash["changes"]
    f1 = (d.raw.get("rba_cash_rate_target") or {}).get("FIRMMCRTD")
    daily = dict(sorted((f1 or {}).get("observations", {}).items()))
    effective = cash["latest"]["effective_date"]
    last = max(effective, max(daily, default=""))[:7]
    months, m = [], changes[0][0][:7]
    while m <= last:
        months.append(m)
        m = shift(m, 1)
    decided = step_series(changes, months)
    values = dict(decided)
    values.update(month_end(daily))
    notes = {}
    if daily:
        end = max(daily)
        if not _f1_month_finished(end, f1.get("publication_date")):
            notes[end[:7]] = f"to {_day_words(end)}"
        table = d.title("rba_cash_rate").split(",", 1)[-1].strip()
        for m in months:
            if m > end[:7] and m in values:
                notes[m] = f"from the {table}"
        moves = [eff for eff, change, _ in changes if eff > end and change]
        if moves:
            for m in months:
                if m >= end[:7] and m in decided:
                    values[m] = decided[m]
            for eff in moves:
                if eff[:7] in values:
                    notes[eff[:7]] = f"from the {table}, in force from {_day_words(eff)}"
    name = f1["title"] if f1 else d.title("rba_cash_rate").split(",")[0]
    units = (f1 or {}).get("units", "per cent").lower()
    s = Series("cash_rate", name, values, "%", f"{units}, end of month", "rba_cash_rate_target" if f1 else "rba_cash_rate",
               "pp", 2, notes)
    _add(d, s)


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
    _apply_icp_release(d)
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


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_FIGURE = re.compile(r"(\d+(?:\.\d+)?)\s*per\s*cent")
_UP = re.compile(r"\b(?:increas\w*|r[io]se\w*|risen|higher|climb\w*|gain(?:s|ed|ing)?)\b", re.I)
# 'eas(?:ed|es|ing)' and not 'eas\w*', which would read the Middle East as a fall.
_DOWN = re.compile(r"\b(?:decreas\w*|f[ae]ll\w*|lower|declin\w*|drop\w*|eas(?:ed|es|ing))\b", re.I)
# Phrases that put a change over a year. Checked before month names, so "over the 12 months to January" and "since
# January last year" are changes over the year, not January's monthly change.
_YEAR = re.compile(r"\b(?:past|over the|previous|last) year\b|\byear-ended\b|\byear earlier\b|\byear to\b"
                   r"|\b(?:12|twelve) months\b", re.I)
# The index's subindices (components), whose changes are not the index's own. The words that name the bulk
# commodities spot prices the "spot" measure of the whole index uses are taken out before this is tested.
_SUBINDEX = re.compile(r"\b(?:subind\w*|components?|rural|non-rural|base metals?|bulk commodit\w*)\b", re.I)
_SPOT_MEASURE = re.compile(r"\bspot prices for the bulk commodities(?: index)?\b|\bbulk commodities spot prices\b", re.I)


@dataclass
class IcpRelease:
    """What the RBA's Index of Commodity Prices release states in its own words.

    month is the month the release covers (from its title). figures maps (measure, currency, period) to the
    change the release states, in per cent: measure is "all" for the index or "spot" for the index with bulk
    commodities spot prices, currency is "SDR" or "AD", and period is a month (YYYY-MM) for a monthly change or
    "year" for the change over the year to the release's month. preliminary holds the months the release calls
    preliminary estimates.
    """

    month: str
    figures: dict[tuple[str, str, str], float]
    preliminary: set[str]
    # The decimal places each figure is stated to, with the same keys as figures
    decimals: dict[tuple[str, str, str], int] = field(default_factory=dict)


def _month_of(name: str, release_month: str) -> str:
    """A month named in a release, as YYYY-MM: the latest such month no later than the release's own month."""
    n = _MONTHS.split("|").index(name.capitalize()) + 1
    y, m = int(release_month[:4]), int(release_month[5:])
    return f"{y if n <= m else y - 1}-{n:02d}"


def icp_release(content: object) -> IcpRelease | None:
    """The changes the RBA's Index of Commodity Prices release states, read from its own sentences. A figure is
    kept only when its clause, or failing that its sentence, settles its direction, currency and period; a clause
    that names a subindex is passed over; a figure stated twice with different values is dropped rather than
    guessed. The measure is "spot" when the clause, or a clause before it in the sentence, names spot prices."""
    if not isinstance(content, dict):
        return None
    title = re.findall(rf"\b({_MONTHS})\s+(\d{{4}})\b", content.get("title") or "")
    if not title:
        return None
    name, year = title[-1]
    month = f"{year}-{_MONTHS.split('|').index(name) + 1:02d}"
    found: dict[tuple[str, str, str], set[float]] = {}
    places_of: dict[tuple[str, str, str], set[int]] = {}
    preliminary: set[str] = set()

    def currency(text: str) -> str | None:
        found_c = {c for c, pat in (("SDR", r"\bSDR\b"), ("AD", r"Australian dollar|A\$"),
                                    ("US", r"US dollar|US\$")) if re.search(pat, text)}
        return found_c.pop() if len(found_c) == 1 else None

    def period_of(text: str) -> str | None:
        if _YEAR.search(text):
            return "year"
        named = re.findall(rf"\b({_MONTHS})\b", text)
        return _month_of(named[0], month) if named else None

    for para in content.get("paragraphs") or []:
        for m in re.finditer(rf"[Pp]reliminary estimates? for ({_MONTHS})\b", para):
            preliminary.add(_month_of(m.group(1), month))
        for sent in re.split(r"(?<=\.)\s+(?=[A-Z])", para):
            if not re.search(r"\bindex\b", sent, re.I):
                continue
            # A clause with two figures, such as 'increased by 0.4 per cent in December in SDR terms and declined 12.0
            # per cent over the past year', is read as one clause for each.
            clauses = [part for clause in re.split(r",\s*", sent)
                       for part in (re.split(r"\s+and\s+", clause) if len(_FIGURE.findall(clause)) > 1 else [clause])]
            for i, clause in enumerate(clauses):
                figs = _FIGURE.findall(clause)
                unchanged = not figs and re.search(r"\bunchanged\b", clause, re.I)
                if len(figs) > 1 or not (figs or unchanged) or _SUBINDEX.search(_SPOT_MEASURE.sub("", clause)):
                    continue
                up, down = bool(_UP.search(clause)), bool(_DOWN.search(clause))
                if figs and up == down:
                    continue
                value = 0.0 if unchanged else float(figs[0]) * (1 if up else -1)
                cur = currency(clause) or (None if re.search(r"dollar|SDR|\$", clause) else currency(sent))
                if cur not in ("SDR", "AD"):
                    continue
                period = period_of(clause) or period_of(sent)
                if period is None and _YEAR.search(para):
                    period = "year"
                if period is None:
                    continue
                measure = "spot" if re.search(r"\bspot\b", ", ".join(clauses[:i + 1]), re.I) else "all"
                key = (measure, cur, period)
                found.setdefault(key, set()).add(value)
                places_of.setdefault(key, set()).add(len(figs[0].partition(".")[2]) if figs else 1)
    figures = {k: v.pop() for k, v in found.items() if len(v) == 1}
    return IcpRelease(month, figures, preliminary, {k: max(places_of[k]) for k in figures})


def _change_bounds(levels: dict[str, float], decimals: int, before: str, p: str) -> tuple[float, float] | None:
    """The lowest and highest change in per cent from before to p that index levels published to decimals places
    allow, each level being within half a unit in its last place of its unrounded value."""
    if before not in levels or p not in levels:
        return None
    a, b, h = levels[before], levels[p], 0.5 * 10 ** -decimals
    if a - h <= 0:
        return None
    return ((b - h) / (a + h) - 1) * 100, ((b + h) / (a - h) - 1) * 100


def _apply_icp_release(d: Data) -> None:
    """Puts the figures the RBA's release states in place of the changes calculated from the index levels, which
    are published to one or two decimal places and so can differ from the release in the last place. Applied only
    when the release covers the same month as the latest index level, and only to a figure the published levels
    allow: one that, at the places it is stated to, could round from a change the unrounded levels give. Any
    other figure was read from the wrong sentence or for the wrong measure, and the calculated change is kept. The
    months the release calls preliminary are noted on every index series."""
    rel = icp_release(d.raw.get("rba_icp_release"))
    level = d.series.get("icp_AI_SDR")
    if rel is None or level is None or rel.month != level.latest:
        return
    d.icp = rel
    group = {"all": "AI", "spot": "AIS"}
    for (measure, cur, period), v in rel.figures.items():
        lag = 12 if period == "year" else 1
        key = f"icp_{'y' if lag == 12 else 'm'}_{group[measure]}_{cur}"
        p = rel.month if period == "year" else period
        s = d.series.get(key)
        levels = d.series.get(f"icp_{group[measure]}_{cur}")
        bounds = _change_bounds(levels.values, levels.decimals, shift(p, -lag), p) if levels else None
        half = 0.5 * 10 ** -rel.decimals.get((measure, cur, period), 1)
        if bounds is None or not bounds[0] - half <= v <= bounds[1] + half:
            continue
        if s is not None and p in s.values:
            d.calculated[(key, p)] = s.values[p]
            s.values[p] = v
            d.stated.add((key, p))
    for key in sorted({k for k, _ in d.stated}):
        s = d.series[key]
        months = [f"{MONTH_NAMES[int(p[5:]) - 1]} {p[:4]}" for p in sorted(p for k, p in d.stated if k == key)]
        s.basis += f", {' and '.join(months)} as stated in the RBA's release"
    for s in d.series.values():
        if s.source == "rba_commodity_prices":
            for p in rel.preliminary:
                if p in s.values:
                    s.notes[p] = "preliminary estimate"


# The band as the RBA's statements word it: '2–3 per cent target band', or 'target range of 2–3 per cent'. A range
# that is not called a target may be of something else, so it is not read.
_BAND = r"(\d+(?:\.\d+)?)\s*(?:–|-|to)\s*(\d+(?:\.\d+)?)\s*per\s*cent"
TARGET_BAND = re.compile(rf"{_BAND}\s+(?:inflation\s+)?target|\btarget\s+(?:range|band)\s+of\s+{_BAND}")
GLOSSARY_BAND = re.compile(r"\bbetween\s+(\d+(?:\.\d+)?)\s+and\s+(\d+(?:\.\d+)?)\s*per\s*cent")


def target_band(d: Data) -> tuple[float, float] | None:
    """The inflation target range as the RBA's latest statement words it, or, since most statements give no figures
    for it, as the RBA's glossary defines the inflation target."""
    for t in d.raw.get("rba_statement", {}).get("paragraphs", []):
        m = TARGET_BAND.search(t)
        if m:
            lo, hi = (g for g in m.groups() if g)
            return float(lo), float(hi)
    entry = d.raw.get("rba_glossary", {}).get("entries", {}).get("inflation target", {})
    m = GLOSSARY_BAND.search(entry.get("definition", ""))
    return (float(m.group(1)), float(m.group(2))) if m else None

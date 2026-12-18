"""Download each candidate source and write what it holds to an output folder, for checking
series codes and file layouts against the live services."""
from __future__ import annotations

import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "inspect")
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "aus-macro-report/0.1"}
ABS = "https://data.api.abs.gov.au/rest"
SDMX_CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
STRUCT = "application/vnd.sdmx.structure+xml;version=2.1"


def get(url: str, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(url, headers={**UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def save(name: str, url: str, accept: str = "*/*", head: int | None = None) -> bytes | None:
    try:
        data = get(url, accept)
    except Exception as e:  # noqa: BLE001
        (OUT / f"{name}.error.txt").write_text(f"{url}\n{e!r}\n")
        print("ERROR", name, e)
        return None
    body = data if head is None else data[:head]
    (OUT / name).write_bytes(body)
    print("OK", name, len(data))
    return data


# ABS dataflows
flows = save("abs_dataflows.xml", f"{ABS}/dataflow/ABS", STRUCT)
if flows:
    root = ET.fromstring(flows)
    lines = []
    for df in root.iter():
        if df.tag.endswith("}Dataflow"):
            name = next((n.text for n in df if n.tag.endswith("}Name")), "")
            lines.append(f"{df.get('id')}\t{df.get('version')}\t{name}")
    (OUT / "abs_dataflows.tsv").write_text("\n".join(sorted(lines)))
    (OUT / "abs_dataflows.xml").unlink()

for flow in ["CPI", "CPI_Q", "LF", "WPI", "ANA_AGG", "ANA_EXP", "ANA_INC", "ANA_HFCE", "LEND_HOUSING", "LEND_BUSINESS",
             "LEND_PERSONAL", "ITGS", "BOP", "IIP", "ERP_Q"]:
    s = save(f"abs_structure_{flow}.xml", f"{ABS}/dataflow/ABS/{flow}/latest?references=all", STRUCT)
    if s:
        root = ET.fromstring(s)
        out = []
        for cl in root.iter():
            if cl.tag.endswith("}Codelist"):
                out.append(f"## codelist {cl.get('id')}")
                for code in cl:
                    if code.tag.endswith("}Code"):
                        nm = next((n.text for n in code if n.tag.endswith("}Name")), "")
                        out.append(f"{code.get('id')}\t{nm}")
            if cl.tag.endswith("}DimensionList"):
                for d in cl:
                    ref = next((x for x in d.iter() if x.tag.endswith("}Ref") and x.get("class") == "Codelist"), None)
                    out.append(f"## dimension {d.get('position')} {d.get('id')} -> {ref.get('id') if ref is not None else ''}")
        (OUT / f"abs_structure_{flow}.txt").write_text("\n".join(out))
        (OUT / f"abs_structure_{flow}.xml").unlink()
    save(f"abs_data_{flow}.csv", f"{ABS}/data/ABS,{flow}/all?lastNObservations=1", SDMX_CSV, head=400_000)

# RBA tables, feeds and pages
for t in ["a2", "f1.1", "f5", "f6", "d1", "d2", "f11.1", "g1", "h5"]:
    save(f"rba_{t}.csv", f"https://www.rba.gov.au/statistics/tables/csv/{t}-data.csv")
for name, url in {
    "rba_rss_media.xml": "https://www.rba.gov.au/rss/rss-cb-media-releases.xml",
    "rba_rss_tables.xml": "https://www.rba.gov.au/rss/rss-cb-changes-to-tables.xml",
    "rba_rss_fx.xml": "https://www.rba.gov.au/rss/rss-cb-exchange-rates.xml",
    "rba_rss_smp.xml": "https://www.rba.gov.au/rss/rss-cb-smp.xml",
    "rba_rss_index.html": "https://www.rba.gov.au/updates/rss-feeds.html",
    "rba_cash_rate.html": "https://www.rba.gov.au/statistics/cash-rate/",
    "rba_mr_26_33.html": "https://www.rba.gov.au/media-releases/2026/mr-26-33.html",
    "rba_smp_index.html": "https://www.rba.gov.au/publications/smp/",
    "rba_smp_outlook.html": "https://www.rba.gov.au/publications/smp/2026/nov/outlook.html",
    "rba_smp_forecast_table.html": "https://www.rba.gov.au/publications/smp/2026/nov/forecasts.html",
    "rba_schedules.html": "https://www.rba.gov.au/schedules-events/",
    "rba_board_schedule.html": "https://www.rba.gov.au/schedules-events/board-meeting-schedules.html",
    "rba_release_schedule.html": "https://www.rba.gov.au/schedules-events/calendar.html",
    "rba_fin_agg.html": "https://www.rba.gov.au/statistics/frequency/fin-agg/2026/fin-agg-1026.html",
    "rba_tables_index.html": "https://www.rba.gov.au/statistics/tables/",
}.items():
    save(name, url)

# BIS
for name, url in {
    "bis_cbpol.csv": "https://stats.bis.org/api/v1/data/WS_CBPOL/M.AU?format=csv&startPeriod=2025-06",
    "bis_xru_m.csv": "https://stats.bis.org/api/v1/data/WS_XRU/M.AU.AUD.A?format=csv&startPeriod=2026-01",
    "bis_xru_d.csv": "https://stats.bis.org/api/v1/data/WS_XRU/D.AU.AUD.A?format=csv&startPeriod=2026-12-01",
}.items():
    save(name, url)

# ABS release pages and calendar
for name, url in {
    "abs_cpi_latest.html": "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/consumer-price-index-australia/latest-release",
    "abs_lf_latest.html": "https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release",
    "abs_wpi_latest.html": "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/wage-price-index-australia/latest-release",
    "abs_na_latest.html": "https://www.abs.gov.au/statistics/economy/national-accounts/australian-national-accounts-national-income-expenditure-and-product/latest-release",
    "abs_lending_latest.html": "https://www.abs.gov.au/statistics/economy/finance/lending-indicators/latest-release",
    "abs_itgs_latest.html": "https://www.abs.gov.au/statistics/economy/international-trade/international-trade-goods/latest-release",
    "abs_bop_latest.html": "https://www.abs.gov.au/statistics/economy/international-trade/balance-payments-and-international-investment-position-australia/latest-release",
    "abs_lf_methodology.html": "https://www.abs.gov.au/methodologies/labour-force-australia-methodology/oct-2026",
    "abs_calendar.html": "https://www.abs.gov.au/release-calendar/future-releases",
}.items():
    save(name, url)

# Treasury
for name, url in {
    "treasury_myefo_index.html": "https://budget.gov.au/content/myefo/index.htm",
    "treasury_budget_index.html": "https://budget.gov.au/index.htm",
    "treasury_myefo_part1.pdf": "https://budget.gov.au/content/myefo/download/01_Part_1.pdf",
    "treasury_bp1.pdf": "https://budget.gov.au/content/bp1/download/bp1_2026-27.pdf",
}.items():
    save(name, url)

# Links worth following on index pages
for page in ["treasury_myefo_index.html", "treasury_budget_index.html", "rba_smp_index.html", "rba_rss_index.html", "abs_calendar.html"]:
    p = OUT / page
    if p.exists():
        links = sorted(set(re.findall(r'href="([^"]+)"', p.read_text(errors="replace"))))
        (OUT / f"{page}.links.txt").write_text("\n".join(links))

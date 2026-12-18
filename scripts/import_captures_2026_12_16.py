"""Archive the source captures made on 16 December 2026.

These responses were captured without direct HTTP access to abs.gov.au and rba.gov.au: most through a
web fetch tool that returns a transcript of the page or API reply, and one RBA statement read in a browser.
Each is archived with its capture method recorded (fetch_tool_transcript or browser_read), so it is never
mistaken for an unmodified HTTP response. With direct access, run build_edition.py --fetch and the
fetchers archive the raw responses themselves.
"""
from pathlib import Path

from ausmacro import archive, registry

CAPTURES = Path(__file__).resolve().parents[1] / "captures" / "2026-12-16"
T = "fetch_tool_transcript"
PLAN = [
    # source id, capture file, archived name, retrieved at (UTC), method, vintage override
    ("abs_cpi_monthly_api", "abs_cpi_monthly_api.csv", "observations.csv", "2026-12-16T11:21:00Z", T, "2026-11-25"),
    ("abs_cpi_quarterly_api", "abs_cpi_quarterly_api.csv", "observations.csv", "2026-12-16T11:21:00Z", T, None),
    ("abs_lf_api", "abs_lf_api.csv", "observations.csv", "2026-12-16T11:06:00Z", T, "2026-11-19"),
    ("abs_cpi_release", "abs_cpi_release.txt", "facts.txt", "2026-12-16T11:21:00Z", T, ...),
    ("abs_lf_release", "abs_lf_release.txt", "facts.txt", "2026-12-16T11:21:00Z", T, ...),
    ("abs_lf_release", "abs_lf_release_2.txt", "facts.txt", "2026-12-16T11:35:00Z", T, ...),
    ("abs_lf_methodology", "abs_lf_methodology.txt", "facts.txt", "2026-12-16T11:21:00Z", T, ...),
    ("abs_lf_methodology", "abs_lf_methodology_2.txt", "facts.txt", "2026-12-16T11:45:00Z", T, ...),
    ("abs_wpi_release", "abs_wpi_release.txt", "facts.txt", "2026-12-16T11:21:00Z", T, ...),
    ("abs_na_release", "abs_na_release.txt", "facts.txt", "2026-12-16T11:21:00Z", T, ...),
    ("rba_cash_rate", "rba_cash_rate.csv", "table.csv", "2026-12-16T11:21:00Z", T, "2026-12-08"),
    ("rba_smp_2026_nov", "rba_smp_2026_nov.txt", "facts.txt", "2026-12-16T11:21:00Z", T, ...),
    ("rba_schedules", "rba_schedules.txt", "facts.txt", "2026-12-16T11:21:00Z", T, None),
    ("abs_na_release", "abs_na_release_2.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("rba_lending_rates", "rba_lending_rates.txt", "facts.txt", "2026-12-16T12:40:00Z", T, "2026-10"),
    ("rba_fin_agg", "rba_fin_agg.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("rba_fin_agg", "rba_fin_agg_2.txt", "facts.txt", "2026-12-16T13:20:00Z", T, ...),
    ("abs_lending_release", "abs_lending_release.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("abs_itgs_release", "abs_itgs_release.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("abs_itgs_api", "abs_itgs_api.csv", "series.csv", "2026-12-16T12:40:00Z", T, "2026-12-03"),
    ("abs_bop_release", "abs_bop_release.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("abs_bop_api", "abs_bop_api.csv", "series.csv", "2026-12-16T12:40:00Z", T, "2026-12-01"),
    ("rba_exchange_rates", "rba_exchange_rates.txt", "facts.txt", "2026-12-16T12:40:00Z", T, "2026-12-16"),
    ("treasury_myefo", "treasury_myefo.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("treasury_myefo", "treasury_myefo_quotes.txt", "quotes.txt", "2026-12-16T12:40:00Z", T, ...),
    ("treasury_budget_bp1", "treasury_budget_bp1.txt", "facts.txt", "2026-12-16T12:40:00Z", T, ...),
    ("bis_cbpol", "bis/cbpol.csv", "series.csv", "2026-12-16T12:40:00Z", T, "2026-11"),
    ("bis_xru_m", "bis/xru_m.csv", "series.csv", "2026-12-16T12:40:00Z", T, "2026-11"),
    ("bis_xru_d", "bis/xru_d.csv", "series.csv", "2026-12-16T12:40:00Z", T, "2026-12-10"),
    ("rba_statement", "rba_statement_2026-12-08.txt", "statement.txt", "2026-12-16T09:40:00Z", "browser_read", ...),
    ("rba_statement", "rba_statement_phrase_check.txt", "phrase_check.txt", "2026-12-16T11:24:00Z", T, ...),
]


def main() -> None:
    reg = registry.load()
    for sid, cap, name, when, method, vintage in PLAN:
        src = reg[sid]
        v = src.get("release_date") if vintage is ... else vintage
        p = archive.store(sid, name, (CAPTURES / cap).read_bytes(), url=src.url, retrieved_at=when,
                          vintage=v, method=method)
        print(p.relative_to(archive.ARCHIVE_ROOT.parent))


if __name__ == "__main__":
    main()

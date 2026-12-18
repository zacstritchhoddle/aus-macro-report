"""Build an edition from the archive.

    python3 build_edition.py            build from what is archived
    python3 build_edition.py --fetch    fetch every registry source first (needs direct access to ABS and RBA)
"""
import argparse
from pathlib import Path

from ausmacro import edition, registry
from ausmacro.sources import abs_api, abs_release, rba

OUT = Path(__file__).resolve().parent / "editions" / "2026-12" / "index.html"


def fetch_all() -> None:
    for src in registry.load().values():
        if src.kind == "abs_sdmx":
            abs_api.fetch(src, vintage=None)
        elif src.kind == "release_facts":
            abs_release.fetch_page(src)  # figures are then read from the archived page into facts.txt
        elif src.kind in ("rba_cash_rate", "rba_statement", "rba_schedule"):
            rba.fetch(src, "page.html")
        elif src.kind == "rss":
            rba.fetch(src, "feed.xml")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args()
    if args.fetch:
        fetch_all()
    page, _ = edition.build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page)
    print(OUT)


if __name__ == "__main__":
    main()

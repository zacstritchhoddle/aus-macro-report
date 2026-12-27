"""AAMR, the Automated Australian Macroeconomic Report.

fetch reads every source named in config/sources.toml into data/, data turns the stored content into series,
and report builds index.html from them, with quotes, verdicts, definitions and charts.
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

"""Australian macro report pipeline.

Stages, each depending only on the ones before it:
registry -> sources (fetchers) -> archive -> series -> transforms -> checks -> charts -> edition
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

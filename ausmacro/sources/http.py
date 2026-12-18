"""Shared HTTP getter with retries and growing waits. Kept at the edge so everything else runs offline."""
from __future__ import annotations

import time
import urllib.request

USER_AGENT = "aus-macro-report/0.1"


def get(url: str, accept: str = "*/*", tries: int = 3, timeout: int = 60) -> bytes:
    wait = 2
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(wait)
            wait *= 2
    raise RuntimeError("unreachable")

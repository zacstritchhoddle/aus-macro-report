"""Shared HTTP getter with retries and growing waits. Kept at the edge so everything else runs offline.

Session.get is what a fetch run uses. Within one run it:
- waits at most TIMEOUT seconds for any one network read, and at most MAX_SECONDS for a whole response
- retries timeouts, dropped connections, truncated responses and server errors (5xx), but not 4xx answers, which
  another try will not change
- stops reading a host after it has timed out MAX_TIMEOUTS times in a row, so one unresponsive publisher cannot use
  up the job's time limit and block every other publisher's update. Any successful read from the host starts the
  count again, so isolated slow reads during a run do not stop it. A response that kept arriving but took longer
  than MAX_SECONDS in all (ReadTimeout) counts once and is not tried again, since another try at the same pace would
  take as long: one slow host then costs at most MAX_TIMEOUTS * MAX_SECONDS, and the sources after it are still read
- stops reading anything once the run's deadline has passed

A read refused for either of the last two reasons raises Skipped, whose message says why.
"""
from __future__ import annotations

import http.client
import socket
import time
import urllib.error
import urllib.request
from typing import Callable
from urllib.parse import urlsplit

USER_AGENT = "aus-macro-report/0.1"
TIMEOUT = 20
MAX_SECONDS = 120
MAX_TIMEOUTS = 2
CHUNK = 1 << 16


class Skipped(Exception):
    """A read that was not made, because its host has stopped answering or the run is out of time."""


class ReadTimeout(TimeoutError):
    """A response that took longer than MAX_SECONDS in all."""


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return True
    return isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, (socket.timeout, TimeoutError))


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 500
    return isinstance(exc, (OSError, http.client.HTTPException))


def _open(url: str, accept: str, timeout: float, budget: float, clock: Callable[[], float]) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    started = clock()
    chunks = []
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        stated = resp.length or 0  # the body's length as the server states it; none for a chunked response
        while True:
            # read1 returns what has arrived. read would wait for a full chunk, so a host sending a few bytes at a time
            # would hold one read well past the budget.
            chunk = resp.read1(CHUNK)
            if not chunk:
                body = b"".join(chunks)
                if len(body) < stated:  # the connection closed early, which read1 does not report
                    raise http.client.IncompleteRead(body, stated - len(body))
                return body
            chunks.append(chunk)
            if clock() - started > budget:
                raise ReadTimeout(f"response took longer than {budget:.0f} s")


class Session:
    """A getter that keeps track, across one run, of hosts that have stopped answering and of the run's deadline."""

    def __init__(self, deadline_seconds: float | None = None, tries: int = 3, timeout: float = TIMEOUT,
                 max_timeouts: int = MAX_TIMEOUTS, clock: Callable[[], float] | None = None,
                 sleep: Callable[[float], None] | None = None, opener: Callable[..., bytes] | None = None) -> None:
        self.clock = clock or time.monotonic
        self.sleep = sleep or time.sleep
        self.opener = opener or _open
        clock = self.clock
        self.deadline = None if deadline_seconds is None else clock() + deadline_seconds
        self.tries, self.timeout, self.max_timeouts = tries, timeout, max_timeouts
        self.timeouts: dict[str, int] = {}  # timeouts in a row per host, since its last successful read

    def _remaining(self) -> float | None:
        return None if self.deadline is None else self.deadline - self.clock()

    def _check(self, host: str) -> None:
        if self.timeouts.get(host, 0) >= self.max_timeouts:
            raise Skipped(f"{host} timed out {self.timeouts[host]} times in a row in this run, so it was not read "
                          "again")
        remaining = self._remaining()
        if remaining is not None and remaining <= 0:
            raise Skipped("the run reached its time limit before this source was read")

    def get(self, url: str, accept: str = "*/*") -> bytes:
        host = urlsplit(url).hostname or ""
        wait = 2.0
        for attempt in range(self.tries):
            self._check(host)
            remaining = self._remaining()
            timeout = self.timeout if remaining is None else max(1.0, min(self.timeout, remaining))
            budget = MAX_SECONDS if remaining is None else max(1.0, min(MAX_SECONDS, remaining))
            try:
                data = self.opener(url, accept, timeout, budget, self.clock)
            except Exception as exc:
                if _is_timeout(exc):
                    self.timeouts[host] = self.timeouts.get(host, 0) + 1
                if isinstance(exc, ReadTimeout) or not _retryable(exc) or attempt == self.tries - 1:
                    raise
                if self.timeouts.get(host, 0) >= self.max_timeouts:
                    raise
                remaining = self._remaining()
                if remaining is not None and remaining <= wait:
                    raise
            else:
                self.timeouts[host] = 0
                return data
            self.sleep(wait)
            wait *= 2
        raise RuntimeError("unreachable")


def get(url: str, accept: str = "*/*", tries: int = 3, timeout: float = TIMEOUT) -> bytes:
    """One read with retries, outside any run (no deadline, no memory of other hosts)."""
    return Session(tries=tries, timeout=timeout).get(url, accept)

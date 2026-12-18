import json
import unittest
from pathlib import Path

from ausmacro import registry

KINDS = {"abs_sdmx", "release_facts", "reference", "abs_csv", "bis_csv", "rba_cash_rate", "rba_statement", "rba_schedule", "rss"}


class RegistryTests(unittest.TestCase):
    def test_every_source_is_complete(self):
        for sid, s in registry.load().items():
            self.assertIn(s.kind, KINDS, sid)
            self.assertTrue(s.url.startswith("https://"), sid)
            self.assertIn(s.update_signal, {"live", "dated", "page"}, sid)
            if s.kind == "abs_sdmx":
                self.assertIn(s.get("key"), s.url)

    def test_calendar_points_at_registered_sources_in_date_order(self):
        reg, cal = registry.load(), registry.calendar()
        self.assertEqual([e["date"] for e in cal], sorted(e["date"] for e in cal))
        for e in cal:
            self.assertIn(e["source"], reg)

    def test_every_registry_url_passed_the_link_check(self):
        log = json.loads((Path(__file__).parent / "link_check_2026-12-16.json").read_text())["results"]
        for s in registry.load().values():
            self.assertTrue(log.get(s.url, {}).get("ok"), s.url)

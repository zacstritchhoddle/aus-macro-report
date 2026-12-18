import tempfile
import unittest
from pathlib import Path

from ausmacro import archive


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_store_then_latest_and_verify(self):
        p = archive.store("s", "a.csv", b"x,1\n", url="https://example.org", retrieved_at="2026-12-16T01:00:00Z",
                          vintage="2026-11-25", method="http", root=self.root)
        path, meta = archive.latest("s", root=self.root)
        self.assertEqual(path, p)
        self.assertTrue(archive.verify(path, meta))
        self.assertEqual(meta["vintage"], "2026-11-25")

    def test_never_overwrites_different_content(self):
        kw = dict(url="u", retrieved_at="2026-12-16T01:00:00Z", vintage="v", method="http", root=self.root)
        archive.store("s", "a.csv", b"one", **kw)
        archive.store("s", "a.csv", b"one", **kw)  # same bytes is fine
        with self.assertRaises(FileExistsError):
            archive.store("s", "a.csv", b"two", **kw)

    def test_latest_picks_newest_vintage_then_time_and_filters_by_name(self):
        for v, t, name in (("2026-10", "2026-11-01T00:00:00Z", "a"), ("2026-11", "2026-12-01T00:00:00Z", "a"),
                           ("2026-11", "2026-12-02T00:00:00Z", "b")):
            archive.store("s", name, v.encode() + t.encode(), url="u", retrieved_at=t, vintage=v, method="http", root=self.root)
        self.assertEqual(archive.latest("s", root=self.root)[1]["filename"], "b")
        self.assertEqual(archive.latest("s", "a", root=self.root)[1]["vintage"], "2026-11")

    def test_real_archive_files_match_their_fingerprints(self):
        for meta_path in archive.meta_files(archive.ARCHIVE_ROOT, "*/*/*"):
            import json
            meta = json.loads(meta_path.read_text())
            self.assertTrue(archive.verify(meta_path.parent / meta["filename"], meta), meta_path)

"""The update job's own shell, run here: the annotation of failed tests, which must name failed subtests, and the
decision to publish on a scheduled run, which must republish a page whose date-driven text changed though no data
did, but not republish every hour. Each test runs the step's script from .github/workflows/update.yml."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from ausmacro import fetch

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "update.yml"
HAVE_TOOLS = shutil.which("bash") is not None and shutil.which("git") is not None


def step_script(name: str) -> str:
    """The run: block of the update job's step with this name, as bash will run it."""
    text = WORKFLOW.read_text(encoding="utf-8")
    job = text[text.index("\n  update:\n"):]
    m = re.search(rf"\n      - name: {re.escape(name)}\n(.*?)(?=\n      - |\Z)", job, re.S)
    assert m, name
    block = re.search(r"(?:^|\n)        run: \|\n(.*)", m.group(1), re.S)
    assert block, f"{name} has no run block"
    return textwrap.dedent(block.group(1))


def bash(script: str, cwd: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "--noprofile", "--norc", "-e", "-c", script], cwd=cwd, env=env, text=True,
                          capture_output=True)


def python_on_path(tmp: Path) -> dict:
    """An environment whose `python` is this interpreter, as on the runner."""
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    (bin_dir / "python").symlink_to(sys.executable)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update(PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", RUNNER_TEMP=str(tmp))
    return env


FAILING = '''
import unittest

class T(unittest.TestCase):
    def test_keywords(self):
        with self.subTest(release="abs_bop_release", series="current_account"):
            self.assertEqual(1, 2)

    def test_positional(self):
        with self.subTest("abs_cpi_monthly"):
            self.assertEqual(1, 2)

    def test_plain(self):
        self.assertEqual(1, 2)
'''


@unittest.skipUnless(HAVE_TOOLS, "needs bash and git")
class AnnotationTests(unittest.TestCase):
    def test_failed_tests_and_subtests_are_named_in_the_annotations(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "test_failing.py").write_text(FAILING)
            out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider",
                                  "test_failing.py"], cwd=tmp, text=True, capture_output=True).stdout
            (tmp / "pytest.txt").write_text(out)
            env = python_on_path(tmp)
            scripts = [step_script("Test"), step_script("Check for secrets and publish")]
            greps = [g for s in scripts for g in re.findall(r"grep -E '[^']+' \"\$RUNNER_TEMP/pytest.txt\"[^\n]*", s)]
            self.assertEqual(len(greps), 2, "both test runs annotate their failures")
            for grep in greps:
                with self.subTest(grep=grep):
                    lines = bash(grep, tmp, env).stdout.splitlines()
                    self.assertEqual(len(lines), 3, out)
                    self.assertTrue(all(l.startswith("::error title=Test failed::") for l in lines))
                    named = "\n".join(lines)
                    for test in ("test_keywords", "test_positional", "test_plain"):
                        self.assertIn(test, named)
                    self.assertIn("current_account", named)
                    self.assertIn("abs_cpi_monthly", named)


@unittest.skipUnless(HAVE_TOOLS and (ROOT / "data" / "manifest.json").exists(), "needs bash, git and fetched data")
class ScheduledPublishTests(unittest.TestCase):
    """The 'Stop if nothing changed' step, on a copy of the project in its own repository."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "repo"
        ignore = shutil.ignore_patterns("__pycache__")
        for part in ("ausmacro", "config", "assets", "data"):
            shutil.copytree(ROOT / part, self.repo / part, ignore=ignore)
        self.env = python_on_path(self.tmp)
        self.env["GITHUB_EVENT_NAME"] = "schedule"
        self.env["GITHUB_OUTPUT"] = str(self.tmp / "output")
        self.git("git init -q -b main && python -m ausmacro.report >/dev/null && git add -A && git commit -qm seed")

    def git(self, script):
        p = bash(script, self.repo, self.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def hourly_check_times(self):
        """What a fetch with nothing new leaves an hour later the same day: only the check times have moved."""
        path = self.repo / "data" / "manifest.json"
        m = json.loads(path.read_text())
        for e in m.values():
            for k in ("checked_at", "last_ok_at"):
                if e.get(k):
                    e[k] = e[k][:-3] + "59Z"
        path.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")

    def decide(self):
        (self.tmp / "output").write_text("")
        p = bash(step_script("Stop if nothing changed"), self.repo, self.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return (self.tmp / "output").read_text().strip()

    def commit_page(self, edit):
        page = self.repo / "index.html"
        page.write_text(edit(page.read_text(encoding="utf-8")), encoding="utf-8")
        self.git("git commit -qam 'page' && git checkout -q -- .")

    def test_nothing_is_published_when_the_page_built_now_is_the_one_published(self):
        self.hourly_check_times()
        self.assertEqual(self.decide(), "publish=false")
        # Built at another minute of the same day: only the footer differs.
        self.commit_page(lambda html: re.sub(r"<footer>.*?</footer>", "<footer>Built earlier</footer>", html, flags=re.S))
        self.hourly_check_times()
        self.assertEqual(self.decide(), "publish=false")

    def test_a_page_whose_date_driven_text_changed_is_published(self):
        # The published page was built on another day: its heading and dateline differ from a page built now.
        self.commit_page(lambda html: re.sub(r'<div class="dateline">Updated [^,<]+', '<div class="dateline">Updated '
                                             'Monday 1 January 2024', html))
        self.hourly_check_times()
        self.assertEqual(self.decide(), "publish=true")

    def test_new_data_is_published(self):
        path = self.repo / "data" / "rba_exchange_rates.json"
        path.write_text(path.read_text().replace('"observations": {', '"observations": {"1999-01-04": 0.6,', 1))
        self.assertEqual(self.decide(), "publish=true")


class SamePageTests(unittest.TestCase):
    def test_only_the_footer_may_differ(self):
        page = '<h1>December 2026</h1><div class="dateline">Updated Monday 21 December 2026</div>{}'
        footer = "<footer>Built 21 December 2026, {} Sydney time from official data.</footer>"
        self.assertTrue(fetch.same_page(page.format(footer.format("9.17 am")), page.format(footer.format("3.17 pm"))))
        self.assertFalse(fetch.same_page(page.format(footer.format("9.17 am")),
                                         page.replace("21 December", "22 December").format(footer.format("9.17 am"))))
        self.assertFalse(fetch.same_page("", page.format("")))


class FetchStepTimeTests(unittest.TestCase):
    def test_the_fetch_step_allows_for_reading_and_for_finding_what_breaks_the_page(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        fetch_step = re.search(r"- name: Fetch every source\n(.*?)\n\n", text, re.S).group(1)
        self.assertIn("--check-page", fetch_step)
        limit = int(re.search(r"timeout-minutes: (\d+)", fetch_step).group(1))
        reading = float(re.search(r"--deadline-minutes (\d+(?:\.\d+)?)", fetch_step).group(1))
        self.assertGreater(limit, reading + fetch.GATE_SECONDS / 60)


if __name__ == "__main__":
    unittest.main()

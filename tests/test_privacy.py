"""Nothing private leaves this computer: the check that runs before every push, on made-up people and secrets."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ausmacro import report

ROOT = Path(__file__).resolve().parent.parent
CHECK = ROOT / "tools" / "privacy_check.py"
HANDLE, NOREPLY = "jcitizen99", "123+jcitizen99@users.noreply.github.com"
AT = "@"  # kept apart so that this file does not itself hold an address the check would refuse
MAIL = "jo.citizen" + AT + "mail.test"


class PushTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        self.repo, self.remote, config = top / "repo", top / "remote.git", top / "gitconfig"
        config.write_text(f"[user]\n\tname = Jo Citizen\n\temail = {MAIL}\n[init]\n\tdefaultBranch = main\n")
        self.config = config
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
            "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_SYSTEM": os.devnull}
        self.git("init", "-q", "--bare", str(self.remote), cwd=top)
        self.git("init", "-q", str(self.repo), cwd=top)
        for key, value in (("user.name", HANDLE), ("user.email", NOREPLY), ("core.hooksPath", str(ROOT / ".githooks"))):
            self.git("config", key, value)
        self.git("remote", "add", "origin", str(self.remote))
        (self.repo / "tools").mkdir()
        (self.repo / "tools" / "privacy_check.py").write_text(CHECK.read_text() if CHECK.exists() else "")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True)

    def commit(self, text="Prices rose.", name="page.txt", message="Update the page"):
        (self.repo / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def push(self):
        return self.git("push", "origin", "main")

    def assert_refused(self, reason, secret=None):
        got = self.push()
        self.assertNotEqual(got.returncode, 0, "the push went through")
        self.assertIn(reason, got.stderr)
        if secret:  # the report itself may be pasted or logged
            self.assertNotIn(secret, got.stderr)
        self.assertEqual(self.git("ls-remote", str(self.remote)).stdout, "")

    def test_an_ordinary_push_goes_through(self):
        self.commit(f"Contact client.services{AT}abs.gov.au. See https://www.rba.gov.au/home/statistical/. By {HANDLE}")
        got = self.push()
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_a_shared_machine_account_is_not_a_private_name(self):
        self.env["LOGNAME"] = "runner"  # the account on GitHub's machines, and an ordinary word
        self.commit("A runner finished first.")
        got = self.push()
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_a_credit_to_claude_is_refused_wherever_it_is(self):
        trailer = "Co-Authored" + "-By: Claude Opus <noreply" + AT + "anthropic.com>"
        for where, commit in (
                ("the commit message", lambda: self.commit(message="Update the page\n\n" + trailer)),
                ("the commit message", lambda: self.commit(message="Update\n\nGenerated " + "with [Claude Code](x)")),
                ("page.txt", lambda: self.commit(trailer)),
                ("the author", lambda: (self.git("config", "user.name", "Claude"), self.commit())),
                ("the author", lambda: (self.env.update(GIT_COMMITTER_NAME="Claude"), self.commit()))):
            with self.subTest(where):
                self.setUp()
                commit()
                self.assert_refused("credit to Claude")
                self.assertIn(where, self.push().stderr)

    def test_a_commit_by_a_bot_is_refused(self):
        bot = "github-actions" + "[bot]"
        trailer = "Co-authored" + f"-by: {bot} <1+{bot}{AT}users.noreply.github.com>"
        for commit in (lambda: (self.git("config", "user.name", bot), self.commit()),
                       lambda: self.commit(message="Update the page\n\n" + trailer)):
            with self.subTest():
                self.setUp()
                commit()
                self.assert_refused("credit to a bot")

    def test_the_hourly_update_commits_as_the_owner(self):
        workflow = (ROOT / ".github" / "workflows" / "update.yml").read_text()
        self.assertNotIn("[bot]", workflow)
        self.assertIn('git config user.name "$OWNER"', workflow)
        self.assertIn('git config user.email "$OWNER_ID+$OWNER@users.noreply.github.com"', workflow)
        self.assertIn("OWNER: ${{ github.repository_owner }}", workflow)
        self.assertIn("OWNER_ID: ${{ github.repository_owner_id }}", workflow)

    def test_the_word_claude_alone_is_not_a_credit(self):
        self.commit("Claude Monet painted.", message="Stop crediting Claude")
        got = self.push()
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_private_text_in_a_file_is_refused(self):
        for reason, text in (("email address", "someone" + AT + "mail.test"),
                             ("your email address", MAIL),
                             ("your name", "by jo citizen"),
                             ("home folder", "/Us" + "ers/jo/report"),
                             ("temporary folder", "/priv" + "ate/tmp/x"),
                             ("mobile number", "04" + "12 345 678"),
                             ("password or key", "gh" + "p_" + "a1B2" * 9)):
            with self.subTest(reason):
                self.setUp()
                self.commit(text)
                self.assert_refused(reason, text)

    def test_a_secret_deleted_in_a_later_commit_is_still_refused(self):
        self.commit(MAIL)
        self.commit("clean")
        self.assert_refused("your email address")

    def test_a_private_commit_message_is_refused(self):
        self.commit(message=f"Ask {MAIL}")
        self.assert_refused("commit message")

    def test_a_commit_under_a_private_identity_is_refused(self):
        self.git("config", "user.email", MAIL)
        self.commit()
        self.assert_refused("author")

    def test_a_file_that_holds_secrets_by_its_name_is_refused(self):
        self.commit("X=1", name=".env")
        self.assert_refused("file name")

    def test_the_authors_public_credit_is_the_only_place_their_name_may_appear(self):
        name = report.AUTHOR.split(",")[0]
        self.config.write_text(self.config.read_text().replace("Jo Citizen", name))
        self.commit(f"Built by {report.AUTHOR}.")
        self.assertEqual(self.push().returncode, 0)
        self.commit(f"Built by {report.AUTHOR}. Call {name}.")
        got = self.push()
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("your name", got.stderr)

    def test_a_push_is_refused_when_the_check_does_not_know_whose_details_to_look_for(self):
        self.commit()
        self.config.write_text("")
        self.assert_refused("git config --global user.email")


class ThisRepositoryTests(unittest.TestCase):
    def test_no_file_here_holds_private_information(self):
        got = subprocess.run([sys.executable, str(CHECK), "--tree"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)


if __name__ == "__main__":
    unittest.main()

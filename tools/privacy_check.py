"""Refuses to publish private information, or a credit to Claude or a bot.

    python3 tools/privacy_check.py --push   run by .githooks/pre-push: everything a push would send
    python3 tools/privacy_check.py --tree   the files as they are now, as the tests and the hourly update run it

A push sends every version of every file in the new commits, so all of them are searched, not only the latest, along
with commit messages, file names and the names and addresses on the commits. This repository is public, so the owner's
own details are never written here: they are read from the computer the check runs on. Findings say what kind of thing
was found and where, never the thing itself. Anything the check cannot do counts as a refusal.
"""
from __future__ import annotations

import getpass
import re
import socket
import subprocess
import sys

# Publishers' contact addresses and addresses that reach nobody.
PUBLIC_EMAIL = re.compile(r"(?:@(?:[\w-]+\.)*gov\.au|@users\.noreply\.github\.com|^noreply@[\w.-]+|@example\.(?:com|org))$", re.I)
EMAIL = re.compile(r"[\w.+-]+(?:\[bot\])?@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I)
RULES = {
    # a path, not part of a web address such as rba.gov.au/home/
    "home folder": re.compile(r"(?<![\w.])/(?:Users|home)/(?!runner\b)\w[\w.-]*"),
    "temporary folder": re.compile(r"/private/(?:tmp|var)/"),
    "mobile number": re.compile(r"(?<![\w.+-])(?:\+61 ?4|04)\d\d[ -]?\d{3}[ -]?\d{3}(?![\w.])"),
    "password or key": re.compile(
        r"gh[pousr]_\w{30,}|github_pat_\w{30,}|\bsk-[\w-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{30,}|\bxox[abprs]-[\w-]{10,}"
        r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|://[^/\s:@\"'<>]+:[^/\s:@\"'<>]+@"),
    "private session link": re.compile(r"claude\.ai/(?:chat|code|share)/\S+|\blocal_[0-9a-f]{8}-[0-9a-f-]{20,}"),
    # the owner is the only author: the lines Claude Code can add to a commit, and its address
    "credit to Claude": re.compile(
        r"co-authored-by\s*:[^\n]*(?:claude|anthropic)|generated\s+(?:with|by)\s+\[?claude|claude-session\s*:"
        r"|noreply@anthropic\.com", re.I),
    "credit to a bot": re.compile(r"co-authored-by\s*:[^\n]*\[bot\]", re.I),
}
CLAUDE = re.compile(r"\b(?:claude|anthropic)\b", re.I)
# The one line about themselves the author has chosen to publish, in the report's About section.
PUBLIC_CREDIT = "Zac Stritch-Hoddle, an economics student at the University of Sydney"
# Accounts that name a machine's role, not a person.
SHARED_ACCOUNTS = {"runner", "ubuntu", "admin", "vscode", "codespace"}
SECRET_FILE = re.compile(r"(?:^|/)(?:\.env(?:\..+)?|\.netrc|id_(?:rsa|ed25519|ecdsa)|credentials\.json|.+\.(?:pem|p12|pfx|key))$", re.I)


def git(*args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], input=stdin, capture_output=True, check=True).stdout


def owner() -> dict[str, re.Pattern]:
    """The details of whoever is using this computer, or none where git has no personal settings, as on GitHub."""
    def setting(key: str) -> str:
        return subprocess.run(["git", "config", "--global", key], capture_output=True, text=True).stdout.strip()

    email = setting("user.email")
    if not email:
        return {}
    found = {"your email address": email, "your email name": email.split("@")[0], "your name": setting("user.name"),
             "your computer's name": socket.gethostname().split(".")[0], "your account name": getpass.getuser()}
    if found["your account name"] in SHARED_ACCOUNTS:
        del found["your account name"]
    # very short words would turn up inside ordinary text
    return {kind: re.compile(rf"(?<![\w-]){re.escape(text)}(?![\w-])", re.I) for kind, text in found.items() if len(text) > 4}


def kinds(text: str, private: dict[str, re.Pattern]) -> list[str]:
    """What private things a text holds."""
    out = [kind for kind, pattern in {**private, **RULES}.items() if pattern.search(text)]
    if any(not PUBLIC_EMAIL.search(address) for address in EMAIL.findall(text)):
        out.append("email address")
    return out


def objects(names: list[str]):
    """The type and content of each git object, in order."""
    raw, at = git("cat-file", "--batch", stdin="\n".join(names).encode()), 0
    for _ in names:
        end = raw.index(b"\n", at)
        _, kind, size = raw[at:end].split()
        yield kind.decode(), raw[end + 1:end + 1 + int(size)].decode("utf-8", "replace")
        at = end + 2 + int(size)


def in_push(refs: str, remote: str, private: dict[str, re.Pattern]) -> list[str]:
    """Findings in everything the push sends that the remote does not already have. refs is what git gives the hook:
    a line for each branch or tag, with its name and commit here and there."""
    sent = [line.split()[1] for line in refs.splitlines() if line.strip()]
    sent = [commit for commit in sent if set(commit) != {"0"}]  # all zeros deletes a branch, which sends nothing
    if not sent:
        return []
    listed = git("rev-list", "--objects", *sent, "--not", f"--remotes={remote}").decode().splitlines()
    names, paths = [], []
    for line in listed:
        name, _, path = line.partition(" ")
        names.append(name)
        paths.append(path)
    out = [f"{kind} in a branch or tag name" for line in refs.splitlines() for kind in kinds(line.split()[0], private)]
    for name, path, (sort, text) in zip(names, paths, objects(names)):
        if sort in ("commit", "tag"):
            head, _, message = text.partition("\n\n")
            who = "\n".join(line for line in head.splitlines() if re.match(r"(?:author|committer|tagger) ", line))
            out += [f"{kind} as the author of commit {name[:9]}" for kind in kinds(who, private)]
            if CLAUDE.search(who):
                out.append(f"credit to Claude as the author of commit {name[:9]}")
            if "[bot]" in who:
                out.append(f"credit to a bot as the author of commit {name[:9]}")
            out += [f"{kind} in the commit message of {name[:9]}" for kind in kinds(message, private)]
        elif sort == "blob":
            out += in_file(path, text, private)
    return out


def in_file(path: str, text: str, private: dict[str, re.Pattern]) -> list[str]:
    out = [f"{kind} in {path}" for kind in kinds(text.replace(PUBLIC_CREDIT, ""), private)]
    if SECRET_FILE.search(path) or kinds(path, private):
        out.append(f"private file name: {path}")
    return out


def in_tree(private: dict[str, re.Pattern]) -> list[str]:
    out = []
    for path in sorted(set(git("ls-files", "-z", "-co", "--exclude-standard").decode().split("\0")) - {""}):
        try:
            with open(path, "rb") as f:
                out += in_file(path, f.read().decode("utf-8", "replace"), private)
        except FileNotFoundError:  # deleted here but not yet committed
            continue
    return out


def main(args: list[str]) -> int:
    private = owner()
    if args[:1] == ["--push"]:
        if not private:
            print("Not pushed: git config --global user.email is not set, so the check cannot tell whose details to look "
                  "for.", file=sys.stderr)
            return 1
        found = in_push(sys.stdin.read(), args[1] if len(args) > 1 else "origin", private)
    elif args == ["--tree"]:
        found = in_tree(private)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    if not found:
        print("Privacy check passed.", file=sys.stderr)
        return 0
    print("Not published. Found:", file=sys.stderr)
    for line in dict.fromkeys(found):
        print("  " + line, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

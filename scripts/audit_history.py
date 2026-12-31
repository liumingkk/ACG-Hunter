"""Scan all locally reachable Git revisions without printing secrets or filenames."""

import json
import re
import subprocess
from collections import Counter, defaultdict

from audit import ASSIGNMENT, DENY, PATTERN, ROOT

EXTRA = re.compile(
    rb"(?i)(?:github_pat_[a-z0-9_]{30,}|gh[pousr]_[a-z0-9]{30,}|AIza[a-z0-9_-]{35}|"
    rb"sk-(?:proj-)?[a-z0-9_-]{24,}|https?://[^/\s:@]+:[^/\s@]+@|"
    rb"[?&](?:sid|access_token|api_key|signature)=[a-z0-9.%_+/-]{12,}|"
    rb"-----BEGIN (?:OPENSSH |EC |DSA |ENCRYPTED )?PRIVATE KEY-----)"
)
PERSONAL = re.compile(rb"(?m)^(?:author|committer|tagger) [^\n]*<([^>\n]+)>")
MASKED = (b"@users.invalid", b"@users.noreply.github.com")


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


FIXTURES = {
    b"tests/regression/books_case.py": b"https://" + b'user:password@example.org"',
    b"tests/test_core.py": b"http://" + b'me:password@localhost:1234"',
    b"tests/test_release.py": b"http://" + b'u:pw@host:89"',
}


def inspect(data, metadata=False, names=()):
    if len(names) == 1:
        fixture = FIXTURES.get(next(iter(names)))
        if fixture:
            data = data.replace(fixture, b"", 1)
    if metadata:
        if any(not address.lower().endswith(MASKED) for address in PERSONAL.findall(data)):
            yield "identity"
        # Structural tree/parent/object IDs are not credentials. Still scan the message.
        headers, sep, body = data.partition(b"\n\n")
        headers = re.sub(rb"(?m)^(?:tree|parent|object) [0-9a-f]+$", b"", headers)
        data = headers + sep + body
    for name, rule in (("sensitive", PATTERN), ("assignment", ASSIGNMENT), ("token", EXTRA)):
        if rule.search(data):
            yield name


def scan():
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise SystemExit("Full history required. Fetch all branches and tags without a depth limit.")
    ids = git("rev-list", "--objects", "--no-object-names", "--all").splitlines()
    if not ids:
        raise SystemExit("No reachable history")
    kinds = Counter()
    findings = []
    paths = set()
    aliases = defaultdict(set)
    for commit in git("rev-list", "--all").splitlines():
        for entry in git("ls-tree", "--full-tree", "-rz", commit.decode()).split(b"\0")[:-1]:
            info, path = entry.split(b"\t", 1)
            paths.add(path)
            aliases[info.split()[-1]].add(path)
    for i, ref in enumerate(git("for-each-ref", "--format=%(refname)").splitlines()):
        if list(inspect(ref)):
            findings.append((f"ref-{i}", "sensitive-ref"))
    # Process one object at a time. Do not dump file contents, paths, or identities to logs.
    with subprocess.Popen(
        ["git", "--no-replace-objects", "cat-file", "--batch"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:
        for oid in ids:
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            actual, kind, size = proc.stdout.readline().split()
            if actual != oid or not size.isdigit():
                raise RuntimeError("Incomplete Git object")
            data = proc.stdout.read(int(size))
            if len(data) != int(size) or proc.stdout.read(1) != b"\n":
                raise RuntimeError("Truncated Git object")
            kinds[kind.decode()] += 1
            if kind == b"tree":
                continue
            for rule in inspect(data, kind in (b"commit", b"tag"), aliases[oid]):
                findings.append((oid[:12].decode(), rule))
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Git scan failed")
    if not kinds["commit"]:
        raise RuntimeError("No commits scanned")
    for i, path in enumerate(sorted(paths)):
        if DENY.search(path.decode("utf8", "replace")) or list(inspect(path)):
            findings.append((f"path-{i}", "sensitive-path"))
    print(json.dumps(dict(objects=kinds, paths=len(paths), findings=findings)))
    return bool(findings)


if __name__ == "__main__":
    raise SystemExit(scan())

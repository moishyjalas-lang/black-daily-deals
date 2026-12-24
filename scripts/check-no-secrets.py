#!/usr/bin/env python3
"""Refuse to publish a key. This repository IS the live website.

WHY THIS IS NOT PARANOIA HERE

Most repositories leak a key into a file nobody serves. This one is the web
root on Cloudflare Pages, so a committed file is a published URL the same
minute. That is not theoretical: until 27 Nov 2026 /claude/affiliate-targets.md,
/docs/BUILD-PLAN.md, /scripts/*.py and the compiled .pyc files all answered
HTTP 200 on the live site. They are 301'd now -- but a redirect is a redirect,
not a secret store, and the file is still in the repository.

So the rule is that the secret must not be in the repository at all, and this
proves it on every push rather than trusting .gitignore to have been right.

WHAT IS PUBLIC ON PURPOSE -- and must not be flagged

js/supabase-config.js carries the Supabase PUBLISHABLE (anon) key. Every
Supabase front end ships one; it is safe because Row Level Security decides
what it can touch. Flagging it would make this check noise, and a noisy check
gets switched off. What must NEVER appear is the SERVICE ROLE key, which
ignores RLS entirely -- so this reads the JWT's own payload and judges by the
role it claims, not by the fact that it looks like a JWT.
"""
import base64
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Each: (label, compiled pattern). Kept narrow -- a pattern that fires on
# ordinary prose trains people to ignore the result.
PATTERNS = [
    ("AWS access key id",      re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub personal token",  re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("GitHub fine-grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{60,}\b")),
    ("Stripe live secret key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{20,}\b")),
    ("Google API key",         re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Supabase secret key",    re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{20,}\b")),
    ("OpenAI key",             re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("Slack token",            re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("private key block",      re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

# Any JWT at all. Whether it matters is decided by reading its payload.
JWT = re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")

# Files that must never be committed whatever is in them.
FORBIDDEN_PATHS = (".env", "scripts/.cj-token")

SKIP_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff",
               ".woff2", ".ttf", ".zip", ".gz", ".pyc", ".pdf", ".mp4")

# Two files are exempt, and only two.
#
#   check-no-secrets.py  states the patterns it looks for, so it matches itself.
#   test_no_secrets.py   plants deliberate fakes -- AWS's own published example
#                        key, a dummy Slack token, a fake PEM header -- because
#                        a test using unrealistic strings would prove nothing
#                        about whether the real shapes are caught.
#
# Both are small, both are read often, and neither has any reason to hold a
# real credential. Nothing else is skipped: an exemption list is how a scanner
# quietly stops scanning.
SKIP_FILES = {"scripts/check-no-secrets.py", "scripts/test_no_secrets.py"}


def tracked_files():
    r = subprocess.run(["git", "ls-files"], cwd=ROOT,
                       capture_output=True, text=True)
    if r.returncode != 0:
        return []
    return [f for f in r.stdout.splitlines() if f]


def jwt_role(token):
    """The 'role' a Supabase JWT claims, or '' if it is not one."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return str(claims.get("role") or "")
    except Exception:                              # noqa: BLE001
        return ""


def scan_text(text):
    """[(label, snippet)] for everything dangerous in this text."""
    hits = []
    for label, rx in PATTERNS:
        m = rx.search(text)
        if m:
            hits.append((label, m.group(0)[:12] + "..."))
    for m in JWT.finditer(text):
        role = jwt_role(m.group(0))
        # anon / publishable is public by design; service_role is not
        if role and role != "anon":
            hits.append(("Supabase %s JWT" % role, m.group(0)[:12] + "..."))
    return hits


def main():
    files = tracked_files()
    if not files:
        print("  not a git checkout, or nothing tracked -- nothing to scan")
        return 0

    problems = []
    for rel in files:
        if rel in SKIP_FILES or rel.endswith(SKIP_SUFFIX):
            continue
        if rel in FORBIDDEN_PATHS or rel.endswith("/.env"):
            problems.append((rel, "committed file that must never be", ""))
            continue
        p = ROOT / rel
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:                          # noqa: BLE001
            continue
        for label, snippet in scan_text(text):
            problems.append((rel, label, snippet))

    print("  scanned %d tracked file(s)" % len(files))
    if problems:
        print("\n  A KEY IS IN THE REPOSITORY. This repo is the live web root,")
        print("  so committing it publishes it.\n")
        for rel, label, snippet in problems:
            print("      %-44s %s %s" % (rel, label, snippet))
        print("\n  Remove it, rotate the key, and put the path in .gitignore.")
        return 1
    print("  no keys found (the Supabase anon key is public by design and allowed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

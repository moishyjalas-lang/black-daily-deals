#!/usr/bin/env python3
"""The secret scanner has to catch real keys AND stay quiet about the anon key.

A scanner that flags js/supabase-config.js on every push is a scanner someone
turns off within a week, and then it catches nothing at all. So the two halves
are tested together: the service-role JWT must be caught, and the publishable
anon JWT -- which every Supabase front end ships on purpose -- must not be.
"""
import base64
import importlib.util
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cns", HERE / "check-no-secrets.py")
cns = importlib.util.module_from_spec(spec)
sys.modules["cns"] = cns
spec.loader.exec_module(cns)

passed = failed = 0


def b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


def jwt(role):
    head = b64({"alg": "HS256", "typ": "JWT"})
    body = b64({"iss": "supabase", "role": role, "iat": 1700000000})
    return head + "." + body + ".c2lnbmF0dXJlLWdvZXMtaGVyZS1ub3QtcmVhbA"


def check(label, text, want_hit, want_label_has=""):
    global passed, failed
    hits = cns.scan_text(text)
    got = bool(hits)
    ok = got == want_hit
    if ok and want_hit and want_label_has:
        ok = any(want_label_has.lower() in l.lower() for l, _ in hits)
    if ok:
        passed += 1
        print("  ok    %-46s %s" % (label, hits[0][0] if hits else "(quiet)"))
    else:
        failed += 1
        print("  FAIL  %-46s hits=%s" % (label, hits))


print("check-no-secrets -- catches real keys, ignores the public one\n")

# THE ONE THAT MATTERS BOTH WAYS
check("Supabase anon JWT stays quiet", "const KEY='%s';" % jwt("anon"), False)
check("Supabase service_role JWT is caught",
      "const KEY='%s';" % jwt("service_role"), True, "service_role")

# the obvious ones
check("AWS access key id", "AWS_KEY=AKIAIOSFODNN7EXAMPLE", True, "AWS")
check("GitHub token", "token ghp_" + "a" * 36, True, "GitHub")
check("GitHub fine-grained PAT", "github_pat_" + "A" * 62, True, "GitHub")
check("Stripe LIVE secret", "sk_live_" + "9" * 24, True, "Stripe")
check("Google API key", "key=AIza" + "B" * 35, True, "Google")
check("Supabase sb_secret_", "sb_secret_" + "x" * 24, True, "Supabase secret")
check("OpenAI key", "sk-" + "T" * 40, True, "OpenAI")
check("Slack token", "xoxb-123456789-abcdefghij", True, "Slack")
check("private key block",
      "-----BEGIN RSA PRIVATE KEY-----\nMIIE...", True, "private key")

# things that must NOT fire, or the check becomes noise
check("ordinary prose", "We use a bearer token for the CJ API.", False)
check("the word secret alone", "The SECRET / service-role key is NEVER here.", False)
check("a Stripe TEST key", "sk_test_" + "9" * 24, False)
check("a short sk- string in prose", "sk-12", False)
check("a hex colour", "background:#e9bf72; color:#AKIA00;", False)
check("an ASIN", "B07X7MC5LQ and B0HSNNFF8V", False)
check("a cache stamp", "/js/ebf-card.js?v=ba582416", False)

# the real file this repo ships must stay quiet
cfg = (HERE.parent / "js" / "supabase-config.js")
if cfg.exists():
    check("the REAL js/supabase-config.js stays quiet",
          cfg.read_text(encoding="utf-8", errors="ignore"), False)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)

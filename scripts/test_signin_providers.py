#!/usr/bin/env python3
"""No sign-in provider may be live unless it avoids Supabase's redirect.

THE BUG THIS EXISTS TO STOP

Supabase's redirect flow sends the browser to

    <project-ref>.supabase.co/auth/v1/authorize?provider=...

and Google then names the host it is returning the visitor to. So a stranger
deciding whether to trust this site was asked to "continue to
ncdmhmgkurfphdrjvhin.supabase.co" -- a random string.

Setting App name in Google Cloud does not fix it. Google shows an app name
only after brand verification, and supabase.co cannot be verified by anyone
here because nobody here owns it. Supabase's own issue #33387 is open on
exactly this. The two real fixes are their paid custom-domain add-on, or an
ID-token flow that never redirects. MJ's instruction was plain: build our own
button so we do not have to pay.

Google now goes through Google Identity Services -- a signed token handed
straight to the page. But `go()` in js/signin.js still holds the redirect for
the thirteen providers that are not switched on yet, and flipping one of those
`live` flags to true is a one-word change that would put the random name back
in front of visitors with nothing to warn anyone.

So this test fails that one-word change.

WHICH PROVIDERS COULD EVER BE SAFE HERE

Supabase's signInWithIdToken accepts google, apple, azure, facebook and kakao.
Anything outside that list has no non-redirect route at all and cannot be made
safe without the paid add-on.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIGNIN = ROOT / "js" / "signin.js"

# Providers that have a route avoiding the redirect, and are wired to use it.
# Adding a name here is a promise that go() sends it somewhere other than
# /auth/v1/authorize -- check that before you add one.
ROUTED_AWAY = {"google"}

# What Supabase's ID-token flow can accept at all. Outside this, the only
# option is the paid custom domain.
ID_TOKEN_CAPABLE = {"google", "apple", "azure", "facebook", "kakao"}

fails = []

if not SIGNIN.exists():
    print("FAIL  js/signin.js is missing")
    sys.exit(1)

text = SIGNIN.read_text(encoding="utf-8")

# Each provider entry looks like: id: 'google', ... live: true
entries = re.findall(r"id:\s*'([a-z]+)'(.{0,400}?)live:\s*(true|false)",
                     text, re.DOTALL)
if not entries:
    fails.append("could not read any provider entries from js/signin.js -- "
                 "if the shape changed, this test must be updated, not deleted")

live = [name for name, _, flag in entries if flag == "true"]

for name in live:
    if name not in ROUTED_AWAY:
        fails.append(
            f"'{name}' is live but is not routed away from Supabase's "
            f"redirect, so Google will show the raw supabase.co host to every "
            f"visitor who presses it"
            + ("" if name in ID_TOKEN_CAPABLE else
               f" -- and '{name}' cannot use the ID-token flow at all, so it "
               f"needs the paid custom-domain add-on before it is fit to ship"))

# google must actually be handed to the ID-token flow, not merely listed above.
if "google" in live:
    # Must be a CALL, not just a mention. A first version of this looked for
    # the bare name and was satisfied by the `typeof EBF.googleSignIn ===
    # 'function'` guard sitting right next to it, so deleting the actual call
    # still passed. The trailing "(" is the whole point.
    handed_over = re.search(
        r"provider\s*===\s*'google'.{0,400}?EBF\.googleSignIn\s*\(",
        text, re.DOTALL)
    if not handed_over:
        fails.append(
            "google is live but go() no longer hands it to EBF.googleSignIn() "
            "-- that is the whole fix for the supabase.co name")

# And the function it is handed to has to exist.
shared = ROOT / "js" / "shared.js"
if shared.exists():
    s = shared.read_text(encoding="utf-8")
    # The DEFINITION, not the name. A substring check passed when the method
    # was renamed to googleSignIn_REMOVED, which still contains "googleSignIn".
    if not re.search(r"googleSignIn\s*\(\s*\)\s*\{", s):
        fails.append("js/shared.js has no googleSignIn() for signin.js to "
                     "call -- Google sign-in would do nothing")
    # The old one-liner must stay gone from the LIVE path.
    #
    # Comments have to come out first, and properly. The /* */ block above
    # signIn() explains the bug and therefore contains the string
    # "auth/v1/authorize" -- a first version of this check skipped only lines
    # starting with "*" and so failed on the very comment documenting the fix.
    # Blanking each comment rather than deleting it keeps line numbers true.
    def strip_comments(src):
        out, i, n = [], 0, len(src)
        in_block = in_line = False
        while i < n:
            two = src[i:i + 2]
            if not in_block and not in_line and two == "/*":
                in_block = True; out.append("  "); i += 2; continue
            if in_block and two == "*/":
                in_block = False; out.append("  "); i += 2; continue
            if not in_block and not in_line and two == "//":
                in_line = True; out.append("  "); i += 2; continue
            ch = src[i]
            if ch == "\n":
                in_line = False
                out.append("\n")
            else:
                out.append(" " if (in_block or in_line) else ch)
            i += 1
        return "".join(out)

    for n, line in enumerate(strip_comments(s).splitlines(), 1):
        if "auth/v1/authorize" in line:
            fails.append(
                f"js/shared.js:{n} is back on Supabase's redirect -- that is "
                f"the line that printed the random supabase.co name")

if fails:
    print("FAIL  a sign-in provider would show the raw supabase.co host:")
    for line in fails:
        print("  - " + line)
    sys.exit(1)

print("OK  sign-in: every live provider avoids Supabase's redirect "
      "(live: %s)" % ", ".join(sorted(live) or ["none"]))

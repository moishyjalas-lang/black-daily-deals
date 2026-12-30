"""Every asset carries its OWN content hash, never a shared one.

30 December. MJ: "there isn't even a coupon to copy over there. The whole
effect is gone."

The chip fix had shipped twice and he had seen neither. Both ships were live
on the server; his browser was serving itself an older copy, and it was right
to. Seven builders shared one constant, ASSET_V, and stamped EVERY asset on
the page with it:

    <link href="/css/ebf-card.css?{ASSET_V}">
    <script src="/js/ebf-card.js?{ASSET_V}">
    <script src="/js/keep-fresh.js?{ASSET_V}">

One number cannot describe several files. The coupons page asked for
?v=c49eff18 before the fix and ?v=c49eff18 after it, while the file behind
that URL changed twice. We told the browser nothing was new, so it did not
look.

A ?v= stamp is a promise that the content behind this URL is THIS content.
Only a file's own hash can make that promise.
"""
import hashlib
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TAG = re.compile(r'(?:href|src)="[^"]*?/?((?:js|css)/[A-Za-z0-9._-]+)\?v=([a-f0-9]{8})"')

PAGES = [
    "coupons/index.html",
    "deals/computers/index.html",
    "glitch/index.html",
    "index.html",
]


def real(rel):
    p = ROOT / rel
    return hashlib.sha256(p.read_bytes()).hexdigest()[:8] if p.exists() else None


class StampsAreTheFilesOwnHash(unittest.TestCase):
    def test_every_stamp_on_every_page_matches_its_file(self):
        bad = []
        for page in PAGES:
            p = ROOT / page
            if not p.exists():
                continue
            for rel, stamp in TAG.findall(p.read_text()):
                want = real(rel)
                if want and want != stamp:
                    bad.append("%s: %s asks ?v=%s, file is %s"
                               % (page, rel, stamp, want))
        self.assertEqual(bad, [], "stale stamps:\n  " + "\n  ".join(bad))

    def test_a_page_does_not_stamp_everything_the_same(self):
        """The exact shape of the bug: one stamp reused for every asset."""
        p = ROOT / "coupons/index.html"
        if not p.exists():
            self.skipTest("coupons page not built")
        stamps = {s for _, s in TAG.findall(p.read_text())}
        self.assertGreater(len(stamps), 3,
                           "every asset shares one stamp -- that is ASSET_V again")


class NoBuilderKeepsAsharedStamp(unittest.TestCase):
    def test_no_builder_defines_ASSET_V(self):
        offenders = [p.name for p in (ROOT / "scripts").glob("build-*.py")
                     if re.search(r'^ASSET_V\s*=', p.read_text(), re.M)]
        self.assertEqual(offenders, [],
                         "a shared stamp is back in: %s" % offenders)

    def test_no_builder_still_interpolates_it(self):
        offenders = [p.name for p in (ROOT / "scripts").glob("build-*.py")
                     if "?{ASSET_V}" in p.read_text()]
        self.assertEqual(offenders, [], "still stamping with ASSET_V: %s" % offenders)


if __name__ == "__main__":
    unittest.main()

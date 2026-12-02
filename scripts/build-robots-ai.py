#!/usr/bin/env python3
"""Keep the AI-crawler rules in robots.txt current from the public list.

Source: github.com/ai-robots-txt/ai.robots.txt (robots.json), the community
list of AI crawlers. It is fetched fresh and vendored to data/ai-robots.json
so a later build still works if the network is unavailable.

The list is NOT copied in wholesale. That would be the easy way and the wrong
one, because it blocks two different kinds of bot:

  * Crawlers that take the site to TRAIN a model. Those we block. They give
    nothing back, and blocking them is what makes the do-not-copy notice and
    the TDM reservation mean something.

  * Agents that fetch a page BECAUSE a shopper asked - ChatGPT-User,
    Claude-User, Perplexity-User and the search-result crawlers. Those bring
    buyers. Blocking them would aim at our own feet: free AI shopping traffic
    is the growth plan, and llms.txt and deals-search exist to court it.

Two more are allowed on purpose and never appear in the block list:

  Google-Extended  governs training AND grounding for Gemini. We want an
                   assistant to find our live prices. Not the Search crawler,
                   so Search is unaffected either way.
  Amazonbot        we are an Amazon Associate. No version of this helps us.

Anything in the list whose purpose is unclear is LEFT ALLOWED. A bot wrongly
blocked costs real shoppers; a bot wrongly allowed costs little, and the
reservation still applies to it in law.

Run:  python3 scripts/build-robots-ai.py
"""

import io
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safe_write                        # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ROBOTS = ROOT / "robots.txt"
VENDORED = ROOT / "data" / "ai-robots.json"
SOURCE = "https://raw.githubusercontent.com/ai-robots-txt/ai.robots.txt/main/robots.json"

BEGIN = "# BEGIN AI training crawlers - scripts/build-robots-ai.py"
END = "# END AI training crawlers"

# Allowed on purpose. See the reasoning above; do not add to this casually.
ALWAYS_ALLOW = {"Google-Extended", "Amazonbot"}

# Blocked whatever the list says this week. These were blocked by hand before
# this script existed, and a training opt-out can be described in terms of the
# features it powers rather than the training it does - Applebot-Extended is
# listed as "Powers features in Siri, Spotlight, Safari", and only its
# description mentions that it trains Apple's foundation models. Without this
# set, a wording change upstream would quietly un-block a crawler we had
# already decided about. ALWAYS_ALLOW still wins over this.
ALWAYS_BLOCK = {
    "GPTBot", "ClaudeBot", "Applebot-Extended",
    "MistralAI-Training", "meta-externalagent",
}


def fetch() -> dict:
    try:
        req = urllib.request.Request(SOURCE, headers={"User-Agent": "EBF-build"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        safe_write.write_json(VENDORED, data)
        print(f"fetched {len(data)} entries from the public list")
        return data
    except Exception as e:                                   # noqa: BLE001
        if VENDORED.exists():
            print(f"fetch failed ({e}); using the vendored copy")
            return json.loads(VENDORED.read_text(encoding="utf-8"))
        raise


def classify(data: dict):
    """-> (block, allow, unclear). Only clear training crawlers are blocked."""
    block, allow, unclear = [], [], []
    for name, e in sorted(data.items(), key=lambda kv: kv[0].lower()):
        if name.startswith("__"):
            continue
        fn = str(e.get("function", "")).lower()
        desc = str(e.get("description", "")).lower()

        trains = ("train" in fn or "dataset" in fn or "data scraper" in fn
                  or "data scrapers" in fn or "llm scraper" in fn)
        # Some entries only admit to training in the description.
        if not trains and ("to train" in desc or "training data" in desc
                           or "train its" in desc or "train their" in desc):
            trains = True
        user_directed = "ai assistant" in fn
        search = "search result" in fn or "search engine" in fn

        # An explicit allow beats everything, including ALWAYS_BLOCK.
        if name in ALWAYS_ALLOW:
            allow.append(name)
        elif name in ALWAYS_BLOCK:
            block.append(name)
        elif user_directed or (search and not trains):
            allow.append(name)
        elif trains:
            block.append(name)
        else:
            unclear.append(name)
    return block, allow, unclear


def main() -> int:
    data = fetch()
    block, allow, unclear = classify(data)
    if not block:
        print("nothing classified as a training crawler - robots.txt left alone")
        return 1

    lines = [
        BEGIN,
        "#",
        "# Generated from github.com/ai-robots-txt/ai.robots.txt, filtered to",
        "# crawlers that take the site to TRAIN a model. Re-run the script to",
        "# refresh. Hand edits here are overwritten; change the script instead.",
        "#",
        f"# {len(block)} blocked. {len(allow)} deliberately allowed, because they are",
        "# search crawlers or agents fetching a page because a shopper asked -",
        "# that traffic is the growth plan. Google-Extended and Amazonbot are",
        f"# allowed on purpose. {len(unclear)} of unclear purpose are left allowed:",
        "# a bot wrongly blocked costs real shoppers.",
        "#",
        "# Reasoning: /ai-use-policy   Reservation: /.well-known/tdmrep.json",
        "",
    ]
    for name in block:
        lines.append(f"User-agent: {name}")
        lines.append("Disallow: /")
        lines.append("")
    lines.append(END)
    blockstr = "\n".join(lines)

    txt = io.open(ROBOTS, encoding="utf-8", newline="").read()

    if BEGIN in txt:
        head, rest = txt.split(BEGIN, 1)
        _, tail = rest.split(END, 1)
        txt = head + blockstr + tail
    else:
        # First run: replace the hand-written block, which this supersedes and
        # whose reasoning is carried in the header above and in the docstring.
        marker = "User-agent: GPTBot"
        if marker not in txt:
            print("could not find where the AI rules start in robots.txt")
            return 1
        head, rest = txt.split(marker, 1)
        tail = rest[rest.index("Sitemap:"):] if "Sitemap:" in rest else ""
        txt = head + blockstr + "\n\n" + tail

    safe_write.write_text(ROBOTS, txt)
    print(f"robots.txt: {len(block)} training crawlers blocked, "
          f"{len(allow)} allowed, {len(unclear)} unclear left allowed")
    print("  blocked includes:", ", ".join(block[:6]), "...")
    print("  allowed includes:", ", ".join(allow[:6]), "...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

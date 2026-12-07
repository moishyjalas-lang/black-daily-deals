#!/usr/bin/env python3
"""How fast a newly switched-on store's products reach the site.

Why this exists
---------------
MJ approved FragranceNet and Verb Products on 7 Dec. Verb is 270 products.
FragranceNet is 36,432 -- about fifteen times the entire catalogue at that
moment. Publishing that in one run means ~36,000 new pages appearing in the
sitemap on the same night, aimed at a Google account that is still working
through 1,490 indexed pages and has already written twice about what it sees.
A site that grows 15x overnight looks like a content farm whether or not it
is one, and that judgement is hard to walk back once crawled.

So a big new store arrives in daily batches instead, best deals first.

The rules
---------
A store with FULL_AT_ONCE products or fewer goes on in full immediately --
there is nothing to stage, and batching 270 products would be ceremony.

A bigger store starts at DAILY_STEP products and gains DAILY_STEP more each
day until the whole catalogue is in. 36,432 at 2,000 a day is about three
weeks of steady growth, which reads like a shop adding stock.

Which products go first is not arbitrary: the ones with a real was-price and
the deepest genuine discount. Those are the pages worth indexing, and the
ones a shopper actually wants. A product with no previous price can never
show a discount, so it waits.

The allowance only ever grows, and it is stored in data/store-rollout.json so
the pace survives a run. Advancing is a separate step (advance-rollout.py) so
that re-running an import twice in one day does not skip a batch ahead.
"""
import json
import os
import pathlib
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Overridable so a test can exercise the real pacing without touching the
# live rollout state. Unset, it is exactly where it always was.
STATE = pathlib.Path(os.environ.get("STORE_ROLLOUT_STATE")
                    or (ROOT / "data" / "store-rollout.json"))

# Both overridable so a test can prove the pacing on a small feed in
# seconds instead of importing thousands of synthetic rows. Unset, they are
# the real numbers.
FULL_AT_ONCE = int(os.environ.get("ROLLOUT_FULL_AT_ONCE") or 1000)
DAILY_STEP = int(os.environ.get("ROLLOUT_DAILY_STEP") or 2000)


def load():
    if not STATE.exists():
        return {}
    try:
        d = json.loads(STATE.read_text())
        return d if isinstance(d, dict) else {}
    except (json.JSONDecodeError, OSError):
        # A broken state file must not silently mean "publish everything".
        raise SystemExit("::error::%s will not parse. Fix or delete it; "
                         "deleting restarts the rollout at %d products."
                         % (STATE, DAILY_STEP))


def save(state):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")


def allowance(mid, total, state=None):
    """How many of this store's products may be published right now."""
    if total <= FULL_AT_ONCE:
        return total
    state = load() if state is None else state
    entry = state.get(str(mid)) or {}
    return min(int(entry.get("allowance") or DAILY_STEP), total)


def rank(offer):
    """Best deals first: a real was-price, then the deepest real discount.

    Sorts so that offers WITH a previous price come before those without,
    because an offer with no was-price can never show a discount and is the
    weakest page we could ask Google to index.
    """
    was = offer.get("original_price")
    price = offer.get("price") or 0
    if was and price and was > price:
        return (0, -round((was - price) / was * 100, 2), offer.get("title") or "")
    if was:
        return (1, 0, offer.get("title") or "")
    return (2, 0, offer.get("title") or "")


def take(offers, mid, state=None):
    """(published, waiting) for one store's offers, best deals first."""
    total = len(offers)
    n = allowance(mid, total, state)
    if n >= total:
        return list(offers), []
    ordered = sorted(offers, key=rank)
    return ordered[:n], ordered[n:]


def advance(mid, total, today=None):
    """Raise one store's allowance by a day's step. Returns (before, after)."""
    state = load()
    key = str(mid)
    entry = state.get(key) or {}
    today = (today or date.today()).isoformat()
    # A store with no entry yet is ALREADY publishing DAILY_STEP products,
    # because that is what allowance() returns when there is nothing stored.
    # Reading the missing entry as 0 made the first advance set the allowance
    # to DAILY_STEP -- exactly what was already in force -- so the opening
    # advance quietly burned a day and published nothing new. Caught by
    # test_store_rollout.py, which is the only reason anyone would ever
    # notice: the site still grew, just a batch behind for ever.
    before = int(entry.get("allowance") or DAILY_STEP)

    if entry.get("advanced") == today:
        return before, before            # already stepped today
    after = min(before + DAILY_STEP, total)
    state[key] = {"allowance": after, "advanced": today, "total": total}
    save(state)
    return before, after

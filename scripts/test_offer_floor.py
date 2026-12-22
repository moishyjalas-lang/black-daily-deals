#!/usr/bin/env python3
"""The 15% floor has to be proven before any store is switched on.

A gate that ships off is easy to get wrong, because nothing fails when it
is broken. These checks run it against offers whose answers are known, so
the day a store joins FLOOR_ENFORCED_STORES the rule has already been shown
to do what its name says.

The case that matters most is the third one: a missing was-price must be
held back, NOT treated as 0% off. Those are different failures and only one
of them is the merchant's fault.
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import offer_rules  # noqa: E402

ON = frozenset({"TestStore"})
fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}: got {got!r}, wanted {want!r}")
        print(f"  FAIL  {name}: got {got!r}, wanted {want!r}")
    else:
        print(f"  ok    {name}")


def offer(**kw):
    base = {"store": "TestStore", "price": "80", "original_price": "100"}
    base.update(kw)
    return base


print("The 15% floor")

# --- what it must let through ------------------------------------------
check("20% off clears the floor",
      offer_rules.meets_floor(offer(), enforced=ON)[0], True)
check("exactly 15% off clears it (floor is inclusive)",
      offer_rules.meets_floor(offer(price="85"), enforced=ON)[0], True)
check("90% off clears it -- the rule has no ceiling",
      offer_rules.meets_floor(offer(price="10"), enforced=ON)[0], True)
check("a stated discount is used when no prices can be compared",
      offer_rules.meets_floor(
          offer(discount=40, original_price=None), enforced=ON)[0], True)
# Found live on 21 Dec: merchants rounding 14.5% up to a stated "15".
check("real prices beat a merchant's rounded-up claim",
      offer_rules.meets_floor(
          offer(price="17.95", original_price="21.00", discount=15),
          enforced=ON)[0], False)
check("and the computed figure is the one reported",
      round(offer_rules.discount_of(
          offer(price="17.95", original_price="21.00", discount=15)), 1), 14.5)

# --- what it must stop -------------------------------------------------
check("14% off is held back",
      offer_rules.meets_floor(offer(price="86"), enforced=ON)[0], False)
check("full price is held back",
      offer_rules.meets_floor(
          offer(original_price="80"), enforced=ON)[0], False)

# --- the one that matters ----------------------------------------------
missing = offer(original_price=None)
ok, why = offer_rules.meets_floor(missing, enforced=ON)
check("no was-price is held back, not read as 0% off", ok, False)
check("and it says so, so nobody blames the merchant's pricing",
      "no previous price" in why, True)
check("discount_of returns None for a missing was-price, never 0",
      offer_rules.discount_of(missing), None)
check("discount_of returns None when the was-price is not higher",
      offer_rules.discount_of(offer(original_price="80")), None)

# A tracked link carries no verified price, so it can never clear the floor
# on a computed discount -- may_claim_discount already refuses it.
check("a bulk link cannot claim a computed discount",
      offer_rules.discount_of(offer(verified_by="bulk_links")), None)

# --- the off switch has to actually be off -----------------------------
check("a store outside the enforced set is untouched",
      offer_rules.meets_floor(offer(store="SomeoneElse", price="99"),
                              enforced=ON)[0], True)
# Not "the set is empty" -- that was only true on day one and would have to
# be edited every time a store earns its place, which makes it a nuisance
# rather than a check. The durable rule is that the set is EXPLICIT: a store
# is enforced because somebody listed it against its own coverage numbers,
# never because it slipped in through a default or a wildcard.
check("the enforced set is a fixed, explicit list",
      isinstance(offer_rules.FLOOR_ENFORCED_STORES, frozenset), True)
check("a store not on that list is never judged",
      offer_rules.meets_floor(
          offer(store="NotListedAnywhere", price="99"))[0], True)
check("a store ON the list is judged",
      all(offer_rules.meets_floor(offer(store=s, price="99"))[0] is False
          for s in offer_rules.FLOOR_ENFORCED_STORES)
      if offer_rules.FLOOR_ENFORCED_STORES else True, True)

# --- the readiness report ----------------------------------------------
rows = offer_rules.report_discount_coverage([
    offer(), offer(price="86"), offer(original_price=None),
    offer(store="Other", original_price=None),
])
check("coverage counts rows that carry a was-price",
      rows["TestStore"]["priced"], 2)
check("coverage counts rows that clear the floor",
      rows["TestStore"]["clears"], 1)
check("a store with no was-prices reports zero priced",
      rows["Other"]["priced"], 0)

# 22 Dec: the floor strips the CLAIM, it does not drop the product. This is
# what lets it apply to every store instead of two: nothing is lost, so there
# is nothing to phase in. A row with no was-price never made a claim at all.
print()
print("The floor removes the claim, not the product:")
under = offer(price="90.00", original_price="100.00")      # 10% off
gone = offer_rules.strip_claim(under)
check("the price survives", gone.get("price"), "90.00")
check("the was-price is gone", "original_price" in gone, False)
check("the discount field is gone", "discount" in gone, False)
check("it is marked as stripped", gone.get("claim_stripped"), True)
check("a stripped row makes no claim at all", offer_rules.discount_of(gone), None)
check("the original row is untouched", under.get("original_price"), "100.00")
# Zeroing would have been read as a real 0% claim by every card builder, which
# is the same silence-versus-zero distinction discount_of turns on.
check("stripped, never zeroed", gone.get("original_price"), None)

print()
if fails:
    print(f"{len(fails)} check(s) failed")
    raise SystemExit(1)
print("all checks passed")

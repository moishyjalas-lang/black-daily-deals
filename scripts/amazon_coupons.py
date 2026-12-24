"""One shape for an Amazon clip coupon, whatever found it.

WHY A SHARED MODULE AND NOT JUST A SCRIPT

Research on 23 Dec settled that there is no Amazon-sanctioned feed of clip
coupons for a publisher, and that the realistic sources are all third-party:

    Keepa API            all 20,300 ASINs, EUR 129/mo tiered, no Amazon requests
    PartnerBoost         enrolled brands only, no published fee
    reader submissions   free, human-checked, long tail
    our own page reader  ~100-150/hour, and named in the Associates licence

MJ has not chosen yet, and the choice is partly about money. So the part that
does not depend on the choice gets built first: one record shape, one merge,
one expiry rule, one file. A source is then a small adapter that produces
records and calls merge() -- swapping Keepa for PartnerBoost later changes
one script and nothing else.

THE RECORD

    asin   -> {
      "text":   "Apply $5.60 coupon",     what to show, as the source said it
      "kind":   "money" | "percent",
      "value":  5.60,
      "seen":   "2026-12-23T04:50:00Z",   when the SOURCE last confirmed it
      "source": "keepa" | "partnerboost" | "reader" | "submission"
    }

"seen" is when the coupon was confirmed, never when our file was written. A
source that reports its own freshness (Keepa's couponHistory) passes that
through, so a chip never claims to be newer than the data behind it.

WHY 24 HOURS

Amazon withdraws clip coupons without notice and there is no expiry signal:
the only evidence is that it stops appearing. So an unconfirmed coupon is a
claim nobody has checked, and after 24 hours it is dropped. The same rule the
CJ coupons follow, and the same reason -- a shopper who clips nothing at
checkout because the coupon is gone has been misled by us.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "amazon-coupons.json"

# 6, not 24. 24 Dec, MJ clicked a clip coupon and found nothing on Amazon.
#
# The 8 coupons on the page had last been CONFIRMED at 20:27 the night
# before -- twelve hours earlier -- and every reader run since had come back
# with none, because Amazon reworded the coupon box and the patterns stopped
# matching. The file refuses to delete an entry without proof, which is
# right, so the stale 8 simply sat there being advertised.
#
# A 24-hour window is far too generous for an offer Amazon withdraws without
# notice. The reader runs every two hours, so 6 hours gives an entry three
# chances to be seen again before it expires. Expiry is not deletion-on-false-
# evidence: it is us declining to keep promising something we have not been
# able to stand behind since this morning.
MAX_AGE_HOURS = 6

# Sources allowed to write, so a typo in an adapter cannot invent one.
SOURCES = ("keepa", "partnerboost", "reader", "submission")


def _now():
    return datetime.now(timezone.utc)


def _stamp(dt=None):
    return (dt or _now()).isoformat(timespec="seconds").replace("+00:00", "Z")


def age_hours(entry, now=None):
    try:
        seen = datetime.fromisoformat(str(entry["seen"]).replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError, TypeError):
        return 1e9
    return ((now or _now()) - seen).total_seconds() / 3600


def record(text, kind, value, source, seen=None):
    """Build one coupon record, or None when it cannot be trusted.

    A coupon we cannot put a number on is refused: "save with coupon" with no
    amount would draw a chip that promises something unquantified, which is
    the kind of claim this site does not make.
    """
    if source not in SOURCES:
        raise ValueError("unknown coupon source: %r" % source)
    if kind not in ("money", "percent"):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    if kind == "percent" and value > 95:
        return None            # a 99% clip coupon is a parse error, not an offer
    if kind == "money" and value > 10000:
        return None
    text = " ".join(str(text or "").split())[:60]
    if not text:
        text = ("Save %g%% with coupon" % value if kind == "percent"
                else "Save $%.2f with coupon" % value)
    return {"text": text, "kind": kind, "value": value,
            "seen": _stamp(seen), "source": source}


def load():
    if not FILE.exists():
        return {}
    try:
        return json.loads(FILE.read_text()).get("products", {}) or {}
    except (ValueError, OSError):
        return {}


def merge(found, source, checked=(), now=None):
    """Fold this run's findings into the file and drop what has expired.

    `found`   asin -> record, what this run confirmed
    `checked` the asins this run actually looked at. An asin that was checked
              and came back WITHOUT a coupon has its entry removed, because
              the source has told us it is gone. An asin that was not checked
              keeps whatever it had until it ages out -- silence is not
              evidence of absence, and treating it as such would make every
              partial run wipe the catalogue.
    """
    now = now or _now()
    old = load()
    checked = set(checked) | set(found)

    kept, expired = {}, 0
    for asin, entry in old.items():
        if asin in checked and asin not in found:
            continue                           # looked, and it is not there
        if age_hours(entry, now) >= MAX_AGE_HOURS:
            expired += 1
            continue
        kept[asin] = entry
    kept.update(found)

    return kept, expired


def write(products, source, note_extra=""):
    """Write the file. Carries `built` so check-data-freshness.py sees it as
    perishable and insists on a scheduled job behind it."""
    from safe_write import write_json          # local import: keeps this importable
    doc = {
        "note": ("Amazon clip coupons for products we list. Each entry records "
                 "when its SOURCE confirmed it; entries are dropped after %d "
                 "hours because Amazon withdraws these without notice. %s"
                 % (MAX_AGE_HOURS, note_extra)).strip(),
        "built": _stamp(),
        "maxAgeHours": MAX_AGE_HOURS,
        "lastSource": source,
        "products": products,
    }
    write_json(FILE, doc)
    return doc

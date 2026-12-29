"""One list of what we do not sell, and one way of matching it.

There were four copies of this list and they had drifted: the type pages
carried 9 of the 35 terms, so pages the other builders filtered were
letting items through. One list, imported everywhere.

Matching is by WHOLE WORD, not substring, which the four copies got
wrong. Substring matching blocked real products we do sell:

    "Trussardi Riflesso" cologne        <- caught by "rifle"
    "Sexy Hair" styling spray           <- caught by "sexy"
    "Casino Royale" model car           <- caught by "casino"
    "Cigar Cologne" by Perfumania       <- caught by "cigar"

so a term only fires when it stands as its own word. Terms that are a
real word inside ordinary product names are handled by PHRASES, which
need two words together, not one.
"""

import re

# single words, matched whole
WORDS = (
    "vape", "vapes", "bong", "bongs", "hookah", "shisha", "dabber",
    "ashtray", "nicotine", "cigarette", "cigarettes",
    "dildo", "dildos", "vibrator", "vibrators", "masturbator",
    "clitoris", "penis", "erotic", "lingerie",
    "pistol", "pistols", "rifle", "rifles", "firearm", "firearms",
    "ammunition", "switchblade", "handgun",
    "roulette",
)

# two or more words that must appear together. These are the terms that
# are harmless alone ("hair", "toy", "machine") but not in this pairing.
PHRASES = (
    "e-cig", "dab rig", "nectar collector", "smoking pipe",
    "tobacco pipe", "rolling paper", "rolling papers",
    "adult toy", "sex toy", "sex toys", "butt plug", "anal plug",
    "cock ring", "nipple clamp", "g spot", "g-spot",
    "slot machine", "online casino", "shotgun shell", "shotgun ammo",
)

_WORD_RE = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(w) for w in WORDS), re.I)

# why a term is matched one way and not the other, so the next person
# does not "simplify" this back into a substring scan
NOTES = {
    "sexy": 'dropped: "Sexy Hair" is a brand and "212 Sexy" a perfume',
    "cigar": 'dropped: "Cigar Cologne" is a fragrance, not tobacco',
    "casino": 'phrase only: "Casino Royale" and hotel gift cards are fine',
    "gun": 'dropped: matches "gunmetal", "begun"; "handgun"/"shotgun" listed instead',
    "knife": "dropped: kitchen and pocket knives are ordinary goods",
    "shotgun": 'phrase only: "shotgun mic" is a camera product',
}


# A weapon word inside the name of a model kit or figure describes the
# model, not a weapon: "Space Wolves Heavy Intercessor with Heavy Bolt
# Rifle" is a box of plastic parts. Only the weapon words are forgiven
# here; the adult and smoking terms are not.
MODELS = ("warhammer", "miniature", "model kit", "figurine", "action figure",
          "scale model", "games workshop", "lego", "nerf", "airsoft toy")
WEAPON_WORDS = frozenset((
    "pistol", "pistols", "rifle", "rifles", "firearm", "firearms",
    "ammunition", "switchblade", "handgun",
))


def is_unfit(*parts) -> bool:
    """True when any part names something we do not sell."""
    blob = " ".join(p for p in parts if p).lower()
    if any(p in blob for p in PHRASES):
        return True
    hit = _WORD_RE.search(blob)
    if not hit:
        return False
    if hit.group(0).lower() in WEAPON_WORDS and any(m in blob for m in MODELS):
        return False          # a model of one, not one
    return True


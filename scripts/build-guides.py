#!/usr/bin/env python3
"""Build the buying-guide pages from one template.

These are original editorial pages. Affiliate networks screening a new site
look for "valuable, original content" and decline sites that are nothing but
product cards pulled from feeds -- which is what this site was.

Rules for anything written here:
  - no invented statistics, no fake testimonials, no unverifiable claims
  - no prices, because prices move and a stale price is worse than none
  - advice that holds whether or not the reader buys through us
Guides live in guides/ and are written in GUIDES below. Run this to rebuild.
"""
import io
import pathlib
import re
from datetime import date

import sys


# ---- per-file cache stamps -------------------------------------------------
# WHY THIS REPLACED A SHARED ASSET_V, 30 Dec:
#
# This file used to carry one constant, ASSET_V, and stamp EVERY asset on the
# page with it: ebf-card.js, ebf-card.css, keep-fresh.js, the lot. One number
# cannot describe several files. Change one of them and the shared stamp is
# either wrong for that file or wrong for all the others.
#
# What it cost: MJ shipped a coupon-chip fix twice and saw neither, because
# the page kept asking for ?v=c49eff18 while the file behind that URL had
# changed underneath it. His browser had every right to serve the copy it
# already had -- we had told it nothing was new. "There isn't even a coupon
# to copy over there. The whole effect is gone."
#
# A stamp is a promise that the content behind the URL is this content. Only
# the file's own hash can make that promise, so each asset now carries its own.
import pathlib as _pl, sys as _sys  # noqa: E402
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import asset_stamp  # noqa: E402


def _v(rel):
    """`v=<hash>` for one asset, read from the file as it stands now."""
    return "v=" + asset_stamp.stamp_of(rel)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import page_shell  # noqa: E402
from site_config import ORIGIN  # noqa: E402
import subscribe_block  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "guides"
CRLF = "\r\n"

IMPACT = "<meta name='impact-site-verification' value='867bab3a-dd80-412d-85fe-af84cd93ccbd'>"
FOVERIFY = '<meta name="fo-verify" content="a48edb20-cf6b-4f83-9ebb-0020a77ab556" />'


def page(title, description, slug, updated, body, back_label="All guides", back_href="/guides/"):
    head = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
{IMPACT}
{FOVERIFY}
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} &mdash; Everyday Black Friday</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{ORIGIN}/guides/{slug}">
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{ORIGIN}/guides/{slug}">
<meta property="og:site_name" content="Everyday Black Friday">
<meta property="og:image" content="{ORIGIN}/assets/hero-ebf.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" href="../assets/favicon-32.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>
  :root{{ --bg:#0f0c08; --card:#1a1613; --gold:#d5a047; --gold2:#f4d18b; --ivory:#fff7e9; --text:#e3d9cb; --muted:#a89a8a; }}
  *{{box-sizing:border-box;}}
  body{{margin:0;background:var(--bg);color:var(--text);font-family:'DM Sans',system-ui,-apple-system,sans-serif;line-height:1.7;}}
  a{{color:var(--gold2);}}
  .wrap{{max-width:760px;margin:0 auto;padding:28px 22px 80px;}}
  /* The room shows through the page, which is the point -- but bare prose
     sitting straight on a bright photo is not readable. This is the same
     frosted glass the deal cards and the standards panels already use, so
     the words stay sharp and the room stays visible behind them. */
  .wrap{{background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
        backdrop-filter:blur(16px) saturate(1.05);
        -webkit-backdrop-filter:blur(16px) saturate(1.05);
        border:1px solid rgba(201,154,78,.20);border-radius:22px;
        margin-top:22px;margin-bottom:40px;}}
  @media(max-width:700px){{ .wrap{{border-radius:0;border-left:0;border-right:0;
        margin-top:0;}} }}

  header.top{{display:flex;align-items:center;justify-content:space-between;padding:6px 0 26px;border-bottom:1px solid rgba(213,160,71,.14);margin-bottom:34px;}}
  header.top img{{height:38px;width:auto;filter:drop-shadow(0 0 10px rgba(237,170,64,.3));}}
  header.top a.home{{color:var(--muted);text-decoration:none;font-size:14px;font-weight:600;}}
  header.top a.home:hover{{color:var(--gold2);}}
  h1{{font-family:'Playfair Display',Georgia,serif;color:var(--gold2);font-size:38px;font-weight:700;margin:0 0 6px;line-height:1.2;}}
  .updated{{color:var(--muted);font-size:14px;margin-bottom:30px;}}
  .standfirst{{font-size:18px;color:var(--ivory);margin-bottom:30px;}}
  h2{{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);font-size:23px;font-weight:700;margin:38px 0 10px;}}
  h3{{color:var(--gold2);font-size:17px;font-weight:700;margin:26px 0 6px;}}
  p,li{{font-size:16px;}}
  ul,ol{{padding-left:20px;}}
  li{{margin-bottom:8px;}}
  .callout{{background:var(--card);border:1px solid rgba(213,160,71,.22);border-radius:16px;padding:20px 22px;margin:22px 0;}}
  .callout strong{{color:var(--gold2);}}
  .muted{{color:var(--muted);font-size:14px;}}
  .guide-list{{list-style:none;padding:0;}}
  .guide-list li{{background:var(--card);border:1px solid rgba(213,160,71,.22);border-radius:16px;padding:18px 20px;margin-bottom:14px;}}
  .guide-list a{{font-size:18px;font-weight:700;text-decoration:none;}}
  .guide-list p{{margin:6px 0 0;color:var(--muted);font-size:14.5px;}}
  footer{{margin-top:50px;padding-top:22px;border-top:1px solid rgba(213,160,71,.14);color:var(--muted);font-size:13px;}}
  footer a{{color:var(--muted);}}
</style>
<link rel="stylesheet" href="../css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="../css/ebf-card.css?v=46f502f3">
<script src="../js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
{subscribe_block.head_tags(prefix="../")}
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="../index.html" aria-label="Everyday Black Friday &mdash; Home"><img src="../assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="{back_href}">&larr; {back_label}</a>
  </header>

  <h1>{title}</h1>
  <div class="updated">Updated {updated}</div>
{body}
{subscribe_block.block()}
  <footer>
    Everyday Black Friday &middot; <a href="../standards.html">Our standards</a> &middot;
    <a href="../privacy.html">Privacy</a><br>
    We earn a commission when you buy through our links, at no extra cost to you.
    That never changes what we tell you here.
  </footer>
</div>
{subscribe_block.script_tag(prefix="../")}
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=05c1b984" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script>
</body>
</html>
"""
    return head.replace("\r\n", "\n").replace("\n", CRLF)


GUIDES = []


def guide(slug, title, description, blurb, body):
    GUIDES.append(dict(slug=slug, title=title, description=description, blurb=blurb, body=body))

guide(
    "spotting-a-fake-discount",
    "How to tell a real discount from a fake one",
    "The tricks that make an ordinary price look like a bargain, and the checks that take ten seconds.",
    "The tricks that make an ordinary price look like a bargain &mdash; and the ten-second checks that catch them.",
    """
  <p class="standfirst">A percentage sign is not evidence. Here is what a discount
  claim is actually made of, and how to test one before you believe it.</p>

  <h2>A discount is a claim about two numbers</h2>
  <p>Every "60% off" is really a claim about two prices: what you pay now, and
  what you supposedly would have paid. The first number is real &mdash; it is on
  the checkout page. The second one is where almost all the trouble lives,
  because nothing forces it to be a price anybody ever paid.</p>
  <p>So when you judge a deal, ignore the percentage and ask one question:
  <strong>where did the higher number come from?</strong></p>

  <h2>The four higher numbers you will meet</h2>

  <h3>1. The manufacturer's list price</h3>
  <p>A suggested price set by the brand, not the shop. For some goods it is
  roughly what things cost. For others &mdash; luggage, jewellery, mattresses,
  fragrance &mdash; it is a number almost nobody has ever charged. A permanent
  "40% off list" is not a sale, it is the price.</p>

  <h3>2. The shop's own earlier price</h3>
  <p>More meaningful, but only if the item genuinely sold at that price for a
  decent stretch. The old trick is to raise a price for a short period and then
  "reduce" it. If a price went up a few weeks before a big sale event and came
  back down during it, you are looking at theatre.</p>

  <h3>3. A price from a different version</h3>
  <p>Comparing a 50&nbsp;ml bottle to the 100&nbsp;ml price, a refurbished unit
  to a new one, last season's model to this one, or a single item to a
  multi-pack. The comparison is real, it is just not to the thing in your
  basket.</p>

  <h3>4. No source at all</h3>
  <p>A struck-through number with nothing behind it. This is the most common one
  and the easiest to spot, because the page never says what the higher number
  is.</p>

  <h2>Checks that take ten seconds</h2>
  <ul>
    <li><strong>Read the small print next to the strike-through.</strong> Honest
    sellers label it: "list price", "was", "compare at". "Compare at" is doing a
    lot of work &mdash; it usually means somewhere, someone, sometimes.</li>
    <li><strong>Search the exact product name</strong> and look at what two or
    three other shops charge today. The street price tells you more than any
    percentage.</li>
    <li><strong>Check the price per unit</strong>, not the price. Per millilitre,
    per sheet, per kilo. Bigger packs are not automatically cheaper, and sale
    pricing is where that reverses most often.</li>
    <li><strong>Look at the delivery cost before you compare.</strong> A lower
    price with higher postage is a common way to win a comparison and lose you
    money.</li>
    <li><strong>Be wary of a countdown.</strong> A timer that resets when you
    reload the page is not a deadline, it is a pressure device.</li>
  </ul>

  <div class="callout">
    <p><strong>What we do about this.</strong> We show a saving only when the
    store itself publishes a was-price in its own feed. If a store sends us a
    price with no was-price, we show the price and no percentage. We do not
    calculate a discount from a list price, and we never invent one. That is why
    some of our products carry no badge at all &mdash; it is not an oversight.</p>
    <p class="muted" style="margin-bottom:0">You can read the rest of our rules
    on the <a href="../standards.html">standards page</a>.</p>
  </div>

  <h2>When a big discount is genuinely real</h2>
  <p>Discounts are not all theatre. Real ones usually have a reason you can name,
  and the reason is often printed right there:</p>
  <ul>
    <li><strong>The model is being replaced.</strong> Last year's version drops
    hard when the new one lands, and it is usually the same product.</li>
    <li><strong>It is end of season.</strong> Coats in spring, garden furniture in
    autumn.</li>
    <li><strong>The packaging is damaged or it is an open box.</strong> Fine for
    most things, worth a thought for a gift.</li>
    <li><strong>It is being discontinued</strong> &mdash; a colour, a size, a
    scent. Good value, but no restock if you love it.</li>
    <li><strong>The seller is clearing stock they paid for</strong>, which is most
    of what sits behind genuinely cheap refurbished electronics.</li>
  </ul>
  <p>If you cannot work out why something is cheap, that is worth a pause. Not
  because it is a scam, but because the usual answer is that it was never
  expensive.</p>

  <h2>The one habit worth keeping</h2>
  <p>Decide what a thing is worth to you <em>before</em> you see the discount.
  Then the percentage cannot do its job on you. A 70% saving on something you did
  not want is not a saving.</p>
""")

guide(
    "buying-fragrance-online",
    "Buying fragrance online without getting burned",
    "Concentrations, testers, batch codes and bottle sizes — what actually decides whether an online fragrance purchase is a bargain or a mistake.",
    "Concentrations, testers, batch codes and bottle sizes &mdash; what decides whether you got a bargain or a mistake.",
    """
  <p class="standfirst">Fragrance is one of the most heavily discounted things
  online, and one of the easiest to get wrong. Most of the confusion comes down
  to four things.</p>

  <h2>1. Concentration is not quality, it is strength</h2>
  <p>The letters after a name tell you how much perfume oil is in the alcohol,
  roughly from least to most:</p>
  <ul>
    <li><strong>Eau de Cologne (EDC)</strong> &mdash; lightest, fades fastest.</li>
    <li><strong>Eau de Toilette (EDT)</strong> &mdash; the common everyday
    strength.</li>
    <li><strong>Eau de Parfum (EDP)</strong> &mdash; stronger, lasts longer,
    usually costs more.</li>
    <li><strong>Parfum / Extrait</strong> &mdash; the most concentrated and the
    most expensive per millilitre.</li>
  </ul>
  <p>Here is the part people miss: the EDT and EDP of the "same" fragrance are
  often <em>not the same scent made stronger</em>. Houses frequently reformulate
  between concentrations, so the EDP can be sweeter, heavier or built around
  different notes. If you loved the EDT, buying the EDP is not a safe upgrade
  &mdash; it is a different purchase.</p>

  <h2>2. "Tester" is not a dirty word</h2>
  <p>A tester is the same liquid as the retail bottle. What it usually lacks is
  the fancy outer box, and sometimes the decorative cap, because it was made for
  a shop counter rather than a gift table. Testers are a legitimate way to pay
  noticeably less for the same juice.</p>
  <p>Two cautions. Buying for a gift, you probably want the full presentation.
  And a listing that says "tester" should say so plainly &mdash; if the word only
  turns up in small print after you have read a full retail description, that is
  a seller hoping you will not notice.</p>

  <h2>3. Price per millilitre, every time</h2>
  <p>Fragrance is sold in sizes that make direct comparison awkward on purpose:
  30, 50, 75, 100, 125&nbsp;ml. The only number that compares is cost per
  millilitre. Divide the price by the size before you decide anything.</p>
  <p>Bigger is usually cheaper per millilitre, but not always during a sale, and
  a big bottle of something you wear twice a year is not a saving. Fragrance does
  age &mdash; most will be noticeably different several years in, faster in heat
  and light.</p>

  <h2>4. Batch codes and where a bottle has been</h2>
  <p>Almost every bottle and box carries a short batch code, usually printed or
  stamped rather than part of the label design. It encodes when the batch was
  made. Free online batch-code checkers will decode most houses, which tells you
  whether you are buying something recent or something that has sat in a
  warehouse for years.</p>
  <p>Older is not automatically bad &mdash; plenty of people deliberately seek
  out older batches of reformulated scents. But you should know which one you are
  buying, especially at a steep discount.</p>

  <div class="callout">
    <p><strong>Storing it properly costs nothing.</strong> Heat, light and
    temperature swings are what age a fragrance, not time alone. A box in a
    cupboard will outlast the same bottle displayed on a sunny bathroom shelf by
    years. The bathroom is the worst room in the house for it.</p>
  </div>

  <h2>Buying something you have never smelled</h2>
  <p>Scent descriptions are close to useless for predicting what you will like,
  because the same notes smell different on different people and the words are
  marketing. If you are buying blind:</p>
  <ul>
    <li><strong>Start with a decant or a small size.</strong> Paying a bit more
    per millilitre to avoid a 100&nbsp;ml mistake is good arithmetic.</li>
    <li><strong>Buy within a family you already know you like</strong> &mdash;
    fresh citrus, woody, sweet gourmand, green, spicy. Family predicts your
    reaction far better than individual notes do.</li>
    <li><strong>Remember projection is personal.</strong> Skin chemistry really
    does change how long something lasts and how far it carries. "Weak" reviews
    often mean "weak on that reviewer".</li>
  </ul>

  <h2>Signs to walk away from a listing</h2>
  <ul>
    <li>No size stated, or the size only appears in a photo.</li>
    <li>A price far below every other seller for a current, in-production
    fragrance, with no explanation such as tester, damaged box or
    discontinued.</li>
    <li>Photographs that are clearly the brand's press image only, with no
    picture of the actual item.</li>
    <li>"Inspired by", "our version of", or "type" &mdash; these are different
    products, legally sold, but they are not the fragrance named.</li>
  </ul>
  <p>The deals we list in beauty come from retailers we are approved with, who
  send us their own prices directly. We do not type prices in by hand and we do
  not estimate them.</p>
""")

guide(
    "what-refurbished-really-means",
    "What &ldquo;refurbished&rdquo; actually means",
    "Manufacturer versus seller refurbished, grading scales, warranties and batteries — how to tell a good refurb deal from a gamble.",
    "Manufacturer versus seller refurbished, grading scales, warranties and batteries &mdash; how to tell a good deal from a gamble.",
    """
  <p class="standfirst">Refurbished is where the real discounts in electronics
  live. It is also the word with the loosest definition in retail, so it pays to
  know what you are being sold.</p>

  <h2>The word covers at least four different things</h2>
  <ul>
    <li><strong>Open box.</strong> Bought, opened, returned, barely used. Often
    within a shop's return window, sometimes never switched on. Usually the best
    condition you can get below new.</li>
    <li><strong>Manufacturer refurbished.</strong> Returned to the brand, tested
    and repaired by them with their own parts, usually reboxed, usually carrying
    a real warranty. The most expensive refurb tier and the lowest risk.</li>
    <li><strong>Seller refurbished.</strong> Restored by a shop or a third-party
    specialist rather than the brand. Quality ranges from excellent to careless,
    and the parts may not be the original manufacturer's.</li>
    <li><strong>Used, described as refurbished.</strong> Cleaned and tested,
    nothing replaced. Perfectly fine if priced as used &mdash; a problem when
    priced as refurbished.</li>
  </ul>
  <p>Those are four different products. The listing's own wording is the only
  thing distinguishing them, so read it rather than the headline.</p>

  <h2>Grades mean whatever the seller says</h2>
  <p>You will see Grade A, B and C, or "excellent / good / fair", or
  "pristine". None of this is standardised across sellers. One shop's Grade B is
  another's Grade A.</p>
  <p>What is worth reading is the <em>description</em> of the grade, which good
  sellers publish: how deep the scratches can be, whether the screen can have
  marks visible when on, whether accessories are original. If a seller offers
  grades but will not define them, treat every grade as the lowest one.</p>

  <h2>The warranty is the real product</h2>
  <p>With refurbished electronics the warranty is doing most of the work of
  protecting you, so it is worth more attention than the cosmetic grade.</p>
  <ul>
    <li><strong>How long?</strong> Anything from 30 days to the full
    manufacturer's term.</li>
    <li><strong>From whom?</strong> The brand, the shop, or a third-party
    insurer. A warranty from a seller who may not exist next year is worth less
    than one from the manufacturer.</li>
    <li><strong>Who pays return postage</strong> on a faulty unit? On a heavy
    item this can be a large fraction of what you saved.</li>
    <li><strong>Repair or replace?</strong> And if replace, with the same model
    or "equivalent"?</li>
  </ul>

  <div class="callout">
    <p><strong>Batteries are the thing to ask about.</strong> On laptops, phones
    and anything cordless, the battery is the part that wears out and the part
    most often <em>not</em> replaced during refurbishment. A good listing states
    the battery health as a percentage or says the battery is new. A listing
    silent on the battery is telling you something.</p>
  </div>

  <h2>Where refurbished is a great idea</h2>
  <ul>
    <li><strong>Monitors and TVs</strong>, where faults show up immediately and
    there is no battery to degrade.</li>
    <li><strong>Desktop computers and servers</strong>, built to be opened and
    repaired, often ex-corporate and lightly used.</li>
    <li><strong>Printers, networking kit, docks</strong> &mdash; dull, durable,
    and heavily discounted because nobody feels excited buying one.</li>
    <li><strong>Previous-generation flagships</strong>, where you are paying for
    last year's best instead of this year's mid-range.</li>
  </ul>

  <h2>Where to think twice</h2>
  <ul>
    <li><strong>Anything whose value is mostly its battery</strong> &mdash;
    earbuds, older phones, cordless vacuums &mdash; unless battery replacement is
    stated.</li>
    <li><strong>Items with consumable parts</strong> that may be near the end of
    their life, such as printers sold without mention of the drum.</li>
    <li><strong>Sealed-unit appliances</strong>, where a repair means replacing
    most of the machine anyway.</li>
    <li><strong>Gifts</strong>, where packaging and the recipient's reaction
    matter as much as the hardware.</li>
  </ul>

  <h2>Five questions before you buy</h2>
  <ol>
    <li>Who refurbished it &mdash; the brand, or the seller?</li>
    <li>What exactly is the warranty, how long, and who honours it?</li>
    <li>What is the battery health, if it has a battery?</li>
    <li>What is in the box &mdash; original charger and cables, or generic?</li>
    <li>What does returning it cost me if it arrives faulty?</li>
  </ol>
  <p>If a listing answers all five, you are probably dealing with someone
  careful. If it answers none, the discount may simply be the price of the
  risk you are taking on.</p>
""")

guide(
    "choosing-a-dash-cam",
    "What actually matters in a dash cam",
    "Resolution is the number on the box; night footage, capacitors, parking mode and the memory card are what decide whether the clip is usable.",
    "Resolution is the number on the box. Night footage, capacitors and the memory card decide whether the clip is usable.",
    """
  <p class="standfirst">A dash cam has one job: produce footage good enough to
  settle an argument. Most of what is printed on the box has little to do with
  whether it manages that.</p>

  <h2>Resolution is the least interesting number</h2>
  <p>4K on the box does not mean a readable number plate. What decides that is a
  combination the box rarely mentions: the sensor, the lens aperture, and the
  <strong>bitrate</strong> &mdash; how much data per second the camera actually
  records. A 1080p camera with a good sensor and a high bitrate will beat a cheap
  4K camera on the footage that matters.</p>
  <p>Treat resolution as a floor, not a ranking. 1080p is enough for most
  situations if the rest is sound.</p>

  <h2>Night is the real test</h2>
  <p>Most of the incidents where footage matters happen in poor light: wet
  evenings, unlit roads, headlight glare, underground car parks. Daytime footage
  from almost any camera looks fine, which is exactly why every sample video is
  shot in daylight.</p>
  <p>When you research a specific model, go and find night footage of it &mdash;
  owners post plenty. Look for whether a number plate stays readable when a car
  passes with headlights on, and whether the picture turns to smeared mush when
  the camera is moving.</p>

  <h2>Supercapacitor, not battery</h2>
  <p>Cheap dash cams use a small lithium battery to save the file after power is
  cut. Better ones use a <strong>supercapacitor</strong>.</p>
  <p>This matters more than it sounds. A car interior gets extremely hot in
  summer and cold in winter, and lithium batteries dislike both &mdash; they
  swell, they fail, and in the worst case they are a fire risk in a sealed car.
  A supercapacitor tolerates the temperature range far better and generally
  outlasts the battery version. For a device that lives on a windscreen, this is
  the single specification most worth paying for.</p>

  <h2>Parking mode needs wiring to be real</h2>
  <p>"Parking mode" is advertised on nearly everything, but it only works if the
  camera still has power with the engine off. That means one of three things:</p>
  <ul>
    <li><strong>Hardwiring</strong> to the fuse box with a kit that cuts off
    before your battery is too flat to start the car. This is the proper way, and
    it is the one that needs either confidence or an installer.</li>
    <li><strong>An always-on 12V socket</strong>, if your car has one. Many switch
    off with the ignition &mdash; check yours rather than assume.</li>
    <li><strong>A separate battery pack</strong>, which avoids touching the car's
    wiring at all and brings the heat question back.</li>
  </ul>
  <p>If a camera is sold with parking mode and no hardwire kit in the box, budget
  for the kit, or treat the feature as not included.</p>

  <div class="callout">
    <p><strong>The memory card is not an accessory.</strong> A dash cam overwrites
    its card continuously, all day, forever. Ordinary cards are not built for that
    and fail, often silently &mdash; the camera appears to be recording and the
    files are corrupt. Use a card rated for continuous recording (sold as
    high-endurance) and check your footage occasionally. The cheapest part of the
    setup is the part most likely to cost you the clip you needed.</p>
  </div>

  <h2>Front-only, or front and rear?</h2>
  <p>A second camera covering behind roughly doubles what you can prove, and
  being hit from behind is common. The trade-off is a cable run down the length
  of the car and a higher price. If you only buy one camera, front is the
  obvious choice; if you ever intend to add rear, check the front unit supports
  it before buying, because many do not.</p>

  <h2>Features worth having, and ones to ignore</h2>
  <h3>Worth having</h3>
  <ul>
    <li><strong>Loop recording</strong>, so it never stops because the card is
    full. Standard, but confirm it.</li>
    <li><strong>A G-sensor</strong> that locks the current file on impact so the
    loop cannot overwrite the one clip you need.</li>
    <li><strong>GPS</strong>, which stamps speed and location onto the footage.
    This cuts both ways and is worth a thought.</li>
    <li><strong>A physically small body</strong>, because a camera that blocks
    your view is a camera you will take down.</li>
  </ul>
  <h3>Mostly noise</h3>
  <ul>
    <li><strong>Lane-departure and collision warnings.</strong> On a windscreen
    camera these are usually too crude to trust and too chatty to leave on.</li>
    <li><strong>Built-in screens.</strong> Pleasant for setup, then you ignore
    them. Phone apps over Wi-Fi are more useful.</li>
    <li><strong>Very wide viewing angles.</strong> Past roughly 160 degrees you
    gain edge distortion and lose detail in the middle, which is where the
    evidence is.</li>
  </ul>

  <h2>Before you fit it</h2>
  <p>Rules on windscreen-mounted devices and on recording vary by country and
  sometimes by state, particularly around audio recording of passengers and where
  on the glass a device may sit. It is worth five minutes checking your own local
  rules, since neither we nor the manufacturer can tell you what applies where
  you drive.</p>
""")


# Added 9 Dec 2026. The site records a price every time it changes and now
# shows that history on 1,313 live deal pages. Nothing on the web explains how
# to READ one, and most sites that show a chart quietly overstate what it
# proves. This guide teaches the shopper to use our best feature and to
# distrust the version of it that claims too much -- ours included.
guide(
    "how-to-read-a-price-history",
    "How to read a price history",
    "A chart of old prices looks like proof. Here is what one can actually tell you, and what no shop can honestly claim.",
    "A chart of old prices looks like proof &mdash; here is what one can really tell you, and where it starts lying.",
    """
  <p class="standfirst">A price history is the most useful thing on a deal page
  and the easiest to overstate. Here is how to read one, and how to spot the
  ones claiming more than anybody could know.</p>

  <h2>What a price history actually is</h2>
  <p>It is a record of what somebody observed, on the days they looked. That is
  all. It is not what the shop charged every day, because nobody watches every
  shop every minute, and a price that rose on a Tuesday and fell back on
  Wednesday leaves no trace if nobody checked on the Tuesday.</p>
  <p>So the first question to ask of any price chart is not &ldquo;how low is it
  now?&rdquo; It is <strong>how long has anyone been watching, and how
  often?</strong></p>

  <h2>&ldquo;Lowest ever&rdquo; is almost always a lie</h2>
  <p>A site that started tracking a product three weeks ago cannot tell you the
  lowest price ever. It can tell you the lowest price in three weeks. Those are
  wildly different claims, and the gap between them is where most price-history
  marketing lives.</p>
  <p>Watch the wording. &ldquo;Lowest ever&rdquo;, &ldquo;all-time low&rdquo;
  and &ldquo;best price we&rsquo;ve seen&rdquo; mean something only if the site
  says <em>since when</em>. If it does not say, assume the window is short and
  the claim is decoration.</p>

  <h2>A price that held is not the same as a price that fell</h2>
  <p>Two charts can both end at $40 and mean opposite things.</p>
  <p>One shows $40 unchanged for six weeks. That is not a deal, it is the price.
  Waiting probably will not help, and neither will hurrying.</p>
  <p>The other shows $70, $65, $70, then $40 this morning. That is a real move,
  and it tells you two things at once: this product does go on sale, and $40 is
  unusual for it. The pattern matters more than the number.</p>

  <h2>Three honest readings</h2>

  <h3>It has moved several times and is now at its lowest recorded point</h3>
  <p>The most useful signal you can get. It does not promise the price will
  never go lower, but you are at the bottom of everything anyone observed.</p>

  <h3>It has never moved</h3>
  <p>Either genuinely stable, or nobody has watched long enough. Check the start
  date. A week of an unchanged price tells you almost nothing. Two months of one
  tells you the &ldquo;was&rdquo; price on the tag is fiction.</p>

  <h3>It rose shortly before a sale</h3>
  <p>The oldest trick there is, and a price history is the only thing that
  catches it. A rise two weeks before a big shopping event, followed by a
  dramatic &ldquo;discount&rdquo; back to roughly the old number, is not a
  discount. The other versions of that trick are in
  <a href="/guides/spotting-a-fake-discount">how to tell a real discount from a
  fake one</a>.</p>

  <h2>What to do with a short history</h2>
  <p>Most price histories you meet will be short, ours included. A short history
  is not useless, it is narrow. It can tell you today is the lowest in the days
  observed. It cannot tell you whether next month is better.</p>
  <p>For something you need now, that is enough. For something you merely want,
  a short history is a reason to look again later rather than a reason to buy.</p>

  <h2>The rule that survives all of this</h2>
  <p>A price history answers one question: is this cheap <em>for this
  product</em>? It does not tell you whether it is the right product, or whether
  the shop next door is cheaper. For that you need the same item at two shops at
  the same moment, which is a different tool and lives on our
  <a href="/compare/">price comparison page</a>.</p>
  <p>And one last thing, which costs nothing to remember: the shop&rsquo;s own
  page is always the final word. Every price anybody shows you, ours included,
  is what was true when it was last checked.</p>
""")


def build():
    OUT.mkdir(exist_ok=True)
    updated = date.today().strftime("%-d %B %Y")
    written = []

    for g in GUIDES:
        html = page(g["title"], g["description"], g["slug"], updated, g["body"])
        path = OUT / f"{g['slug']}.html"
        io.open(path, "w", encoding="utf-8", newline="").write(html)
        written.append(path.name)

    items = "".join(
        f'    <li><a href="{g["slug"]}.html">{g["title"]}</a>\r\n'
        f'      <p>{g["blurb"]}</p></li>\r\n'
        for g in GUIDES
    )
    index_body = (
        '  <p class="standfirst">Written by us, not pulled from a feed. No\r\n'
        '  affiliate link changes what any of these say.</p>\r\n'
        f'  <ul class="guide-list">\r\n{items}  </ul>\r\n'
    )
    index = page("Buying guides",
                 "Practical buying guides from Everyday Black Friday - how to judge a discount, "
                 "and what actually matters when you buy fragrance, refurbished tech or a dash cam.",
                 "", updated, index_body,
                 back_label="Back to deals", back_href="../index.html")
    # The index page's own canonical is /guides/, not /guides/index.
    index = index.replace(f'<link rel="canonical" href="{ORIGIN}/guides/">',
                          f'<link rel="canonical" href="{ORIGIN}/guides/">')
    io.open(OUT / "index.html", "w", encoding="utf-8", newline="").write(index)
    written.append("index.html")

    for name in written:
        data = (OUT / name).read_bytes()
        crlf = data.count(b"\r\n")
        bare = data.count(b"\n") - crlf
        assert bare == 0, f"{name} has {bare} bare LF"
        print(f"  guides/{name}  ({len(data):,} bytes, CRLF {crlf})")
    print(f"{len(written)} pages written")


if __name__ == "__main__":
    build()

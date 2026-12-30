#!/usr/bin/env python3
"""The gate. One definition of "is this safe to ship", run in two places.

WHY THIS EXISTS
---------------
On 7 Dec the CJ refresh failed five times overnight, and the protections that
would have caught it already existed -- in .github/workflows/pr-check.yml,
which runs on pull requests. Every change that broke it went straight to main,
so the gate never ran. A guard nobody passes through is not a guard.

Two things follow, and this file is both of them:

1. The same checks now run on a push to main, not only on a pull request.
2. They live in ONE script, so what CI runs and what can be run locally before
   pushing cannot drift apart. Two copies of a checklist become two different
   checklists.

Run it before pushing:   python3 scripts/gate.py
CI runs the same thing.  Exit code 0 means green, 1 means do not ship.

WHAT IT DOES NOT DO
-------------------
It uses no secrets and calls no outside service, so it stays runnable on a
fork and cannot leak a key. It judges the files on disk -- this branch -- not
the deployed site. Checking the live site is the Daily self-check's job.
"""

import subprocess
import sys
import time

# Each step: (what it is called, the command, why it is here).
# The "why" is printed on failure, because a red gate with no explanation gets
# switched off rather than fixed.
STEPS = [
    (
        "The gate can run at all in CI",
        ["python3", "scripts/check-gate-imports.py"],
        "pr-check.yml installs nothing, so a script that needs a package "
        "passes here and dies there. That is how the gate went green locally "
        "and red in CI on 7 Dec, six steps in, on one import line. First "
        "step, because a gate that cannot run is worth less than no gate.",
    ),
    (
        "Every page that shows a card loads the card's design",
        ["python3", "scripts/check-card-assets.py"],
        "MJ asked three separate times for the card design to be on every "
        "card on the site, and it kept not being, because the answer was "
        "checked by eye one page at a time. 128 pages were missing "
        "js/ebf-card.js -- every type/ page, the Black Friday page after a "
        "rebase dropped the edit, the glitch shelf which never had it. A "
        "card without it renders on the OLD look, right beside the new one, "
        "which is the doubling he has objected to from the start.",
    ),
    (
        "Every workflow rebuilds what the gate rebuilds",
        ["python3", "scripts/check-rebuild-list.py"],
        "On 22 Dec the gate ran build-type-pages.py and not one gated "
        "workflow did, so the gate wrote type/*.html itself and then failed "
        "the run for leaving them unstaged. 'amazon shelf check' died that "
        "way at 16:38 after finishing all its real work. Adding the missing "
        "line to each workflow would fix today and drift again the next time "
        "a builder joins the gate, so this compares the lists instead.",
    ),
    (
        "Rebuild everything this branch generates",
        ["python3", "scripts/build-type-pages.py"],
        "The pages must be a pure function of the committed catalogue. If "
        "this cannot run, nothing below means anything.",
    ),
    (
        "Rebuild the sitemaps",
        ["python3", "scripts/build-sitemap.py"],
        "The sitemap is the only channel Google actually reads. Google has "
        "never adopted IndexNow, so a broken sitemap is invisible to it.",
    ),
    (
        "The shared connector behaves",
        ["python3", "scripts/test_net.py"],
        "net.py decides what gets retried and when a run gives up. If its "
        "rules drift, a slow service can hang a refresh again -- which is "
        "exactly what happened on 7 Dec.",
    ),
    (
        "Each store's products sort by its own categories",
        ["python3", "scripts/test_rakuten_categories.py"],
        "classify() used to read Anker's category map whatever merchant the "
        "row came from, so a new store could be registered and still have "
        "every category thrown away -- 36,000 perfumes sorted by rules "
        "written for power stations.",
    ),
    (
        "Every script still parses on the Python CI publishes with",
        ["python3", "scripts/check-python-floor.py"],
        "This workspace runs 3.13 and CI runs 3.11. On 21 Dec a backslash "
        "in an f-string compiled here, built the pages here and passed the "
        "whole gate here -- then failed the moment CI rebuilt the site. The "
        "version that builds accepted it and the version that publishes "
        "refused, so nothing local could warn you.",
    ),
    (
        "The 15% floor holds, and holds OFF until a store is ready",
        ["python3", "scripts/test_offer_floor.py"],
        "A gate that ships switched off fails silently: nothing breaks when "
        "it is wrong, so nothing tells you. The case that matters is a "
        "missing was-price being held back rather than read as 0% off -- "
        "get that backwards and the floor deletes 4,212 products over an "
        "absent field the merchant never sent.",
    ),
    (
        "No sign-in provider shows the raw supabase.co host",
        ["python3", "scripts/test_signin_providers.py"],
        "Supabase's redirect sends visitors to <project-ref>.supabase.co, and "
        "Google then names that host -- so a stranger deciding whether to "
        "trust this site was asked to continue to a random string. Google only "
        "shows an app name after brand verification and supabase.co cannot be "
        "verified by anyone here, so no Google Cloud setting touches it. "
        "Google now uses the ID-token flow, but go() still holds the redirect "
        "for the thirteen providers that are off, and flipping one live flag "
        "to true would put the random name back in front of everyone with "
        "nothing to warn anybody.",
    ),
    (
        "Only one script decides what a ?v= stamp is",
        ["python3", "scripts/test_asset_stamp.py"],
        "Three scripts stamped the same attribute in three formats -- sha256 "
        "8 hex, a date plus 4, and sha1 10 -- and each undid the others. The "
        "gate believes stamp-assets.py, so whichever ran last left main "
        "'stale'; re-stamping fixed it until the next daily run wrote the "
        "other form back. That loop brought the same four pages back stale on "
        "22 Dec, in PR #18 and again on 28 Dec, looking like a new bug each "
        "time. A fourth convention would reopen it and would look just as "
        "reasonable as the first three.",
    ),
    (
        "Our campaigns agree with Amazon's own Active list",
        ["python3", "scripts/test_reconcile_campaigns.py"],
        "Amazon listed 19 active campaigns while our file held 40, and every "
        "one of the 21 undated rows was among the 21 that were over -- which "
        "is why nothing could ever expire them. The first attempt ran "
        "sync-campaigns.py against the live list: it refuses to guess when a "
        "brand has several rows on one shelf, which is right for adding and "
        "wrong for reconciling, so it added a second Shark at 25% beside the "
        "stale 18% and turned 40 campaigns into 47. Reverted. Reconciling "
        "rests on a stronger fact: Amazon's Active list is the WHOLE truth "
        "about what is active, so a brand absent from it is retired and a "
        "brand on it overwrites our rate and date on every row we hold. The "
        "one case it must never guess is a brand listed at two different "
        "rates: it stops and changes nothing.",
    ),
    (
        "A synced campaign becomes real cards, with nothing invented",
        ["python3", "scripts/test_sync_campaigns.py"],
        "459 campaign products were on file and only 61 had a live price. "
        "The other 398 showed as a brand-name tile -- no photo, no price -- "
        "because they were stored as brand+title text in November and never "
        "entered the price feed, so they could never become cards. Every ASIN "
        "that comes through the sync now reaches data/amazon-asins.json, "
        "which is what gives a product Amazon's own photograph and today's "
        "price. The other half is that nothing is ever filled in with a "
        "guess: a campaign showing no end date keeps none rather than being "
        "given an invented one, because that would be inventing a fact about "
        "someone else's brand agreement. These also hold the four separate "
        "Dream Pairs campaigns apart -- brand alone is not identity -- and "
        "keep the unfit filter on everything that arrives.",
    ),
    (
        "A Creator campaign stops counting on its own end date",
        ["python3", "scripts/test_expire_campaigns.py"],
        "Nothing checked these dates at all. IT Cosmetics ended on 17 "
        "December and was still treated as a live 30% campaign thirteen days "
        "later; eight more were due to end on 31 December with nothing "
        "watching; 21 had no end date and could never expire. The rate is "
        "never shown to a shopper, so an expired campaign does not lie to "
        "anyone browsing -- it lies to us, and we push the wrong brands on "
        "the strength of it. The check needs nothing from Amazon, so it can "
        "run at night; and it never invents an end date for a campaign that "
        "has none, because that would be inventing a fact about someone "
        "else's brand agreement.",
    ),
    (
        "Nothing sits in a department Amazon does not file it under",
        ["python3", "scripts/test_shelf_department.py"],
        "9,456 of 26,115 product slots -- 36% -- were in the wrong "
        "department, because a shelf matched on one shared word in a title. "
        "auto/body held CeraVe body lotion and a makeup brush set; "
        "jewelry-watches/ball held flying orb toys and hacky sacks; "
        "baby/bowls held fourteen DOG bowls while pets/bowls-hydration sat "
        "empty waiting for those exact products. Someone who finds "
        "moisturiser under Auto stops believing the rest of the site, and a "
        "shelf with the wrong stock on it is worse than one that says it is "
        "empty. The seed carries Amazon's own browse-node department: where "
        "it disagrees with the shelf, Amazon is right and one shared word is "
        "not evidence.",
    ),
    (
        "Every asset carries its own hash, never a shared stamp",
        ["python3", "scripts/test_per_file_stamps.py"],
        "MJ saw the same coupon fix fail to appear twice. Both ships were "
        "live on the server; his browser kept serving itself an older copy, "
        "and it was right to. Seven builders shared one constant, ASSET_V, "
        "and stamped EVERY asset on the page with it -- the coupons page "
        "asked for ?v=c49eff18 before the fix and ?v=c49eff18 after it, while "
        "the file behind that URL changed twice. One number cannot describe "
        "several files. A ?v= is a promise that the content behind this URL "
        "is THIS content, and only a file's own hash can make it. This holds "
        "both halves: every stamp on a page must equal its file's hash, and "
        "no builder may go back to one stamp for everything.",
    ),
    (
        "The Amazon clip-coupon chip is pressable, and never claims a code",
        ["python3", "scripts/test_clip_chip.py"],
        "MJ: \"there isn't even a coupon to copy over there. The whole effect "
        "is gone.\" He was right. An Amazon clip coupon has NO code -- it is a "
        "tick-box on Amazon's page -- so the chip was a plain span, correct "
        "and completely dead, while his confetti fired on 4 store codes and "
        "none of the 19 Amazon ones. It now fires his full celebration on press "
        "and lets the click carry on to the card, which already opens the "
        "Amazon page where the tick-box is. It must NOT become a link -- the "
        "card is already an <a> and an anchor inside an anchor is invalid, "
        "which is how the first attempt silently did nothing -- and it must "
        "never offer to copy a code that does not exist, nor open the banner "
        "whose artwork says a code is ready to paste.",
    ),
    (
        "Empty shelves are searched with words Amazon can match",
        ["python3", "scripts/test_discover_keywords.py"],
        "51 shelves sat empty for days while Amazon sold plenty of what they "
        "were for. The pipeline was fine and the budget was fine: the shelf "
        "slug was being sent to Amazon as the entire query. \"bowls "
        "hydration\" is our name for a shelf, not a thing anyone sells, so it "
        "matched nothing on every run. The queries now carry the department "
        "for context and try the head noun alone. Gift cards are excluded "
        "outright -- a $50 Amazon gift card costs $50 and will never be 15% "
        "off, so those four shelves were burning budget forever.",
    ),
    (
        "Jobs that share the Amazon product list do not undo each other",
        ["python3", "scripts/test_amazon_seed.py"],
        "Four jobs write data/amazon-asins.json. On 29 Dec the shelf check lost "
        "979 moves to a top-up that published first, and the new discovery job "
        "added products with no shelf, which the top-up crashed on, and "
        "touched the file often enough that every scheduled top-up would "
        "have skipped itself.",
    ),
    (
        "One filter list, and it blocks without blocking real products",
        ["python3", "scripts/test_unfit.py"],
        "There were four copies of the do-not-sell list and they had drifted: "
        "the type pages carried 9 of the 35 terms, so guns and sex toys passed "
        "through pages the other builders filtered. Unifying them naively was "
        "worse -- substring matching blocked 25 real products, including Sexy "
        "Hair, Trussardi Riflesso cologne and a Casino Royale model car. The "
        "list is now one file matched by whole word, and this test holds both "
        "ends: what must be blocked, and what must stay for sale.",
    ),
    (
        "The coupon reader can see past the first thousand products",
        ["python3", "scripts/test_coupon_queue.py"],
        "PostgREST will not send more than 1,000 rows however large a limit "
        "you ask for, and it does not say so. The reader asked for 5,400 and "
        "was handed 1,000 every run, so it chose its 900 reads from the top "
        "1,000 by discount and re-read them for days -- 94% of the 17,434 "
        "products that qualify had never been checked for a coupon once. "
        "The count sat near 30 and looked like Amazon being stingy.",
    ),
    (
        "The coupon+sale feed demands both, and reads Amazon's own words",
        ["python3", "scripts/test_coupon_deals.py"],
        "A coupon alone is not a deal and a sale alone is not a coupon. The "
        "wording matters too: \"You pay $254.99\" on a $299.99 product is a $45 "
        "coupon, and reading it as the amount would print \"$254.99 coupon\" on "
        "the card.",
    ),
    (
        "The homepage rail reshuffles, and cannot empty itself",
        ["python3", "scripts/test_reshuffle.py"],
        "EBF_CATALOG is {cats: [{slug, name}]} -- a list. reshuffle.js read it "
        "as a map, found zero departments, matched no products and returned "
        "without touching the rail. It failed safe, which is why nobody would "
        "have noticed: the homepage looked right and simply never moved. This "
        "reads both files and checks they still agree about the shape.",
    ),
    (
        "The hourly rotation does not make the shop worse",
        ["python3", "scripts/test_rotate.py"],
        "MJ asked for every page to change every hour. The obvious way is to "
        "shuffle, and that is the one thing that must not happen -- the pages "
        "are best-first on purpose. The rotation only moves products within "
        "bands of near-equal discount. These run the real js/rotate.js and "
        "check the best deal still leads, bands never cross, nothing is lost, "
        "and the page genuinely still changes.",
    ),
    (
        "A deal badge counts down and goes off on time",
        ["python3", "scripts/test_deal_timer.py"],
        "Tested live on /deals/computers/: a card whose end time was moved to "
        "twenty seconds away still read 'ends in 11 days', and after the time "
        "passed it STILL read it and stayed on the page. ebf-card.js draws the "
        "badge once and returns early ever after, so 'ends in 5 days' was a "
        "sentence printed at page load, not a timer. These hold the countdown "
        "to counting down, expiring on time, and taking the card with it only "
        "once the price agrees the deal is over.",
    ),
    (
        "The staleness watchdog speaks once per outage",
        ["python3", "scripts/test_stale_alarm.py"],
        "A watchdog that looks every three hours and shouts every time it "
        "looks is the full inbox MJ asked not to get; one that shouts once "
        "and forgets misses the next outage. Two bugs were caught writing "
        "this: the flag recorded staleness but not that he had been told, so "
        "one episode sent three emails; and quietening the alarm cleared the "
        "flag, so a long outage started over and alarmed again every other "
        "look. Both looked correct in the code.",
    ),
    (
        "The coupon refusal alarm fires for real problems only",
        ["python3", "scripts/test_throttle_verdict.py"],
        "Amazon refuses this reader now and then, and every refusal measured "
        "so far cleared itself on the next run two hours later. Failing on "
        "the first one emailed MJ about something already fixed -- 25 Dec and "
        "28 Dec both. Before that it was four identical emails in one day. "
        "The rule now waits for a second refused run in a row, which is the "
        "one that means the back-off is not winning. Get this backwards and "
        "either he is paged for nothing or a coupon file going stale for real "
        "says nothing at all.",
    ),
    (
        "The store registry and the workflows still agree",
        ["python3", "scripts/check-stores.py"],
        "Job 1's fault was three refresh workflows drifting into three "
        "different builds of the same site -- 37 steps, 36 and 8 -- with "
        "Geekbuying silently skipping the script whose absence dropped 478 "
        "products off their shelves. The build is shared now, so that cannot "
        "recur; what can still drift is the per-store part. This fails when a "
        "workflow stops running the importer the registry names, stops "
        "passing a declared secret, or carries a cadence in a system the "
        "registry says does not own it. Proved against all four kinds of "
        "drift rather than only being seen to pass.",
    ),
    (
        "The deal score ranks right, and both copies agree",
        ["python3", "scripts/test_deal_score.py"],
        "Job 4 exists because ordering on percent off alone put a 70%-off "
        "$4 phone case above a 35%-off $600 television. The score lives "
        "twice -- js/deal-score.js for the shelves, scripts/deal_score.py "
        "for the picker and poster -- because page scripts have no module "
        "system. Two copies drift, and a shelf ordered by one rule while "
        "the poster picks by another is worse than either. This runs the "
        "real function out of both.",
    ),
    (
        "The 15% floor holds on the Amazon side too, in all three copies",
        ["python3", "scripts/test_live_deal_floor.py"],
        "The floor lives in three places -- the two JS readers and the "
        "fetcher -- because plain page scripts have no module system to "
        "share it. Three copies drift. This runs the real rule out of each "
        "file, so a change to one that the others did not get fails here "
        "rather than on the site. It also holds the line that made the "
        "difference on 22 Dec: current_counts() counts live deals, not "
        "mapped ASINs. Counting mappings is what let 144 shelves sit thin "
        "behind a number saying they were full.",
    ),
    (
        "Both importers stamp what they import",
        ["python3", "scripts/test_importer_stamps.py"],
        "The freshness rules were right on 7 Dec and held the whole "
        "catalogue back -- 2,366 products, 0 publishable -- because nothing "
        "was feeding them. If the stamp call is removed the storefront goes "
        "quietly empty and the only symptom is a number in a report.",
    ),
    (
        "One odd product cannot take a whole store down",
        ["python3", "scripts/test_problem_tray.py"],
        "A single Verb row stopped the entire import on 7 Dec and MJ got a "
        "failure email over one shampoo. An unreadable row is set aside now "
        "-- but a merchant changing their file's shape must still stop the "
        "run, or the store silently shrinks to whatever still parses.",
    ),
    (
        "The offer rules behave (MJ's acceptance test)",
        ["python3", "scripts/acceptance-add-store.py"],
        "One rule decides whether a deal may be shown on the storefront, the "
        "posting hub and the text feed. If it drifts, a sold-out or stale "
        "deal keeps being posted after it has gone from the site.",
    ),
    (
        "Nothing links to a page that does not exist",
        ["python3", "scripts/check-links.py"],
        "A link to a missing page is a dead end for a visitor and a 404 for "
        "Googlebot.",
    ),
    (
        "A part for a thing is not the thing",
        ["python3", "scripts/test_product_types.py"],
        "The gift planner showed a laptop battery and a replacement screen "
        "under Screens and gadgets. Negative words fix it; this stops them "
        "being lost the next time a phrase list is widened.",
    ),
    (
        "Every stocked subcategory can be reached by browsing",
        ["python3", "scripts/sync-catalog-js.py", "--check"],
        "A subcategory with products but no browse chip is invisible: the "
        "department page looks fine, so nobody notices. Water Filters sat "
        "like that with 252 products on the day it was built.",
    ),
    (
        "The category tree still covers every live product",
        ["python3", "scripts/check-category-tree.py"],
        "A category tree is the change that looks tidy in a diff and quietly "
        "empties a page. Rename one subcategory and the products on it stop "
        "matching their own department.",
    ),
    (
        "Every page can actually be reached by a shopper",
        ["python3", "scripts/check-reachable.py"],
        "The Beauty showroom shipped working, live, and linked from nowhere: "
        "clicking Beauty still went to the old page. Live and reachable are "
        "different claims and only one of them had been checked.",
    ),
    (
        "The two refresh workflows have not drifted apart",
        ["python3", "scripts/check-workflows.py"],
        "A build step added to one refresh path and not the other means one "
        "feed quietly stops producing something the other does.",
    ),
    (
        "Shelf references and load-more pages have not drifted",
        ["python3", "scripts/check-shelf-drift.py"],
        "Two silent drifts on 27 Dec. data/category-tree.json and the deals/ "
        "folders disagreed on 182 of 636 slugs, so 314 cards carried a data-sub "
        "naming a shelf with no folder -- the same ampersand got wrong in both "
        "directions on three separate nights. And 14 load-more page files sat "
        "past what more.json promises, holding 224 cards of which 44 pointed at "
        "deal pages that no longer exist, so raising the count to match the "
        "files would have published 44 clickable 404s. Both were valid data and "
        "a wrong site, which is the shape no other check sees.",
    ),
    (
        "Products have not fallen off their shelves",
        ["python3", "scripts/check-shelf-coverage.py"],
        "On 18 Dec I rebuilt the catalogue by hand without the steps that "
        "assign shelves, and 478 products fell off theirs -- the whole Diecast "
        "block included -- live for half an hour. Every other check passed: "
        "the data was valid and the site was wrong. Nothing said so, and I "
        "found it by counting products on the live site, which is luck, not a "
        "system.",
    ),
    (
        "The CJ coupon importer reads what CJ actually sends",
        ["python3", "-I", "scripts/test_cj_coupons.py"],
        "A coupon shown after it has expired is worse than no coupon: the "
        "shopper types it at a checkout and it fails. This proves the expiry, "
        "the not-yet-started case, the US-only rule and CJ's '.0' timestamps "
        "against the exact shapes probe run 51156955239 returned.",
    ),
    (
        "A refresh can yield a push race without losing a shelf",
        ["python3", "scripts/check-publish-generated.py"],
        "publish.sh yields when another run has already published a complete "
        "build, and refuses to yield if the commit carries anything outside "
        "its GENERATED pattern -- the guard added on 22 Dec after a yield "
        "destroyed three new source files. On 23 Dec that guard failed a "
        "whole Rakuten refresh over glitch/index.html, which "
        "build-glitch-shelf.py writes like any other shelf and which simply "
        "was not in the pattern. The guard was right about what it saw; the "
        "list it checks against was wrong. This proves every directory a "
        "build script writes is in that list, so a generated file can never "
        "again be mistaken for hand-written source.",
    ),
    (
        "A glitch can never empty a shelf",
        ["node", "scripts/test_deal_swap.js"],
        "MJ, 24 Dec: 'make sure that it just only goes [if] something glitch "
        "happened ... don't go off the table, that would be very scary.' A "
        "card is retired only on proof the deal died -- out of stock, or the "
        "price climbed back up. Every kind of not-knowing keeps the card, and "
        "a whole pass is refused if the feed answers for too few cards or "
        "says too many are dead, because a sudden total loss is a bug until "
        "proven otherwise -- the same instinct as check-store-floors.py. 42 "
        "tests, and most of them are the ways this could wrongly empty a "
        "shelf: feed silent, feed null, feed rejecting, feed hanging, feed "
        "claiming everything is dead, a shelf of another store's cards.",
    ),
    (
        "A job that commits one file can still rebase",
        ["python3", "scripts/check-rebase-autostash.py"],
        "24 Dec: the step that keeps the CJ run-health ledger across a failed "
        "import committed the ledger, lost the push race, and then could not "
        "rebase -- 'cannot pull with rebase: You have unstaged changes', "
        "because the failed import had left a dozen other files dirty and the "
        "step deliberately commits only the one. The single file worth "
        "keeping from that run was thrown away. Four other workflows had the "
        "same latent flaw and had simply not lost a race yet. A job that "
        "stages everything is fine; a job that commits one path must rebase "
        "with autoStash.",
    ),
    (
        "A silent zero and a rejected token never look the same",
        ["python3", "scripts/test_cj_transport.py"],
        "24 Dec: CJ returned 0 products on three runs running. Every store "
        "printed '0  0' with the reason column blank, because gql() caught "
        "every exception and looked at neither curl's exit code nor the HTTP "
        "status -- so a dead network, an expired token, a rate-limit and a "
        "502 HTML page were all indistinguishable from an empty shelf. Four "
        "hours passed with the catalogue going stale and nothing able to say "
        "why. These drive the interpreter with fake replies (CJ_PAT is a "
        "GitHub secret, so the real API cannot be called from a workstation) "
        "and check both halves: every failure mode is reported, and a "
        "genuinely empty feed is NOT -- because an alarm that cries wolf on "
        "quiet stores is one nobody reads.",
    ),
    (
        "No key is in the repository",
        ["python3", "scripts/check-no-secrets.py"],
        "This repository IS the live web root on Cloudflare Pages, so a "
        "committed file is a published URL the same minute -- /claude/*.md "
        "and /scripts/*.py both answered 200 on the live site until 27 Nov. "
        "They are 301'd now, but a redirect is not a secret store. This reads "
        "every tracked file and judges a Supabase JWT by the role in its own "
        "payload, so the publishable anon key that every front end ships "
        "stays quiet and a service-role key is refused.",
    ),
    (
        "The secret scanner catches keys and ignores the public one",
        ["python3", "scripts/test_no_secrets.py"],
        "Half of this check is that it stays QUIET. A scanner that flags "
        "js/supabase-config.js on every push is one someone switches off "
        "within a week, after which it catches nothing. So both halves are "
        "proved: ten real key shapes caught, and the anon JWT, Stripe test "
        "keys, ASINs and cache stamps left alone.",
    ),
    (
        "Give Amazon's products a route onto the subcategory shelves",
        # NOT RUN BY THE GATE -- deliberately. See LIVE_DATA_BUILDERS in
        # scripts/check-rebuild-list.py. This fetches from Amazon, so running
        # it here rebuilds the data from whatever Amazon holds at CI time,
        # minutes or hours after the commit. Every page downstream then
        # differs from its committed copy and check 43 goes red on work that
        # is perfectly correct. It runs in rebuild-generated.sh and
        # rebuild-site.py, before staging, which is where refreshing belongs.
        ["python3", "-c", "pass"],  # build-amazon-subcats.py: see above
        "The same gap as the type pages, one level up. 326 of the 402 "
        "subcategory shelves were empty and 50 more were under the 25-item "
        "bar the hub builder needs before it will let Google index a page -- "
        "so most of MJ's shelves were pages nobody could find, holding "
        "nothing. Amazon had 12,331 products in stock at 15% off or better. "
        "MJ, 24 Dec: 'why don't you ask the Amazon thing to pull from it as "
        "well... I want at least 50, with the 50 with the best deals.' Writes "
        "ASINs only: Operating Agreement 2(h) allows titles and prices to be "
        "cached 24 hours, and this repository is the live site and is kept.",
    ),
    (
        "Give every shelf a product type before anything classifies stock",
        ["python3", "scripts/autofill-types.py"],
        "A shelf fills by: search Amazon for its name, classify what comes "
        "back, match the type to the shelf. The middle step knew 264 things "
        "and had no type for a hammer, pliers, a hex key, a sander or a "
        "nailer, and 'grinder' meant only a coffee grinder, so stock fetched "
        "for those shelves had nowhere to land. MJ, 25 Dec: 'Automatic. So "
        "when I give you more subcategories, you also fill.' This runs first "
        "so a shelf added today has a type before classification. It reads "
        "the committed category tree and adds nothing once a shelf has a "
        "type, so it cannot churn the build.",
    ),
    (
        "Give Amazon's products a route onto the type pages",
        # NOT RUN BY THE GATE -- deliberately. See LIVE_DATA_BUILDERS in
        # scripts/check-rebuild-list.py. This fetches from Amazon, so running
        # it here rebuilds the data from whatever Amazon holds at CI time,
        # minutes or hours after the commit. Every page downstream then
        # differs from its committed copy and check 43 goes red on work that
        # is perfectly correct. It runs in rebuild-generated.sh and
        # rebuild-site.py, before staging, which is where refreshing belongs.
        ["python3", "-c", "pass"],  # build-amazon-types.py: see above
        "build-type-pages.py reads four pool files and Amazon is in none of "
        "them, so not one of its 20,282 products could reach a /type/ page. "
        "122 types had nothing at all while the stock to fill them was "
        "already fetched and already discounted -- Pillow 403, Router 108, "
        "Mattress 60. The shelves were not empty because we have nothing. "
        "This writes a type slug and a list of ASINs; titles are read to "
        "decide the type and thrown away, because Amazon allows a 24-hour "
        "cache and this repository is the live website root. The pages fetch "
        "the titles live in the browser.",
    ),
    (
        "Rebuild the everyday-items band from today's staples",
        # NOT RUN BY THE GATE. See LIVE_DATA_BUILDERS in
        # scripts/check-rebuild-list.py: it fetches from Amazon, so running it
        # here rebuilds from stock that moved after the commit.
        ["python3", "-c", "pass"],  # build-everyday-items.py: see above
        "MJ, 24 Dec: 'when I said useful items ... I meant like toilet paper, "
        "tissues and all these type of stuff.' The old band asked a "
        "department-shaped question and answered earbuds, trash bags and "
        "chargers. This searches every Amazon row by staple NAME, on word "
        "boundaries -- a substring search for 'ring' matched 1,277 products "
        "when the true count was 173. ASINs only reach the repository; titles "
        "and prices load in the browser, because Amazon's terms allow a "
        "24-hour cache and a file here is published and kept. If the feed is "
        "unreachable it leaves yesterday's file alone rather than writing a "
        "thin one over a good one.",
    ),
    (
        "Rebuild the coupons page from today's codes",
        # NOT RUN BY THE GATE. See LIVE_DATA_BUILDERS in
        # scripts/check-rebuild-list.py: it fetches from Amazon, so running it
        # here rebuilds from stock that moved after the commit.
        ["python3", "-c", "pass"],  # build-coupons-page.py: see above
        "/coupons/ was a 404 until 24 Dec -- there had never been a coupons "
        "page. The codes themselves were live on the cards all along. This "
        "rebuilds the page from the two coupon files so an expired code "
        "leaves it, and so a code added by a refresh appears. Amazon's half "
        "is ASINs only: titles and prices arrive in the browser, because a "
        "file in this repository is published and kept and Amazon's terms "
        "allow a 24-hour cache.",
    ),
    (
        "Every department answers at the path a person types",
        ["python3", "scripts/build-redirects.py", "--check"],
        "Every department hub lives at /deals/<department>/. Checked live on "
        "24 Dec, the bare path -- the one a person types and the one an old "
        "link carries -- answered 404 for 32 of the 33. MJ reported two of "
        "them, /electronics/ and /coupons/; /electronics/ turned out to be "
        "one of thirty-two. _redirects now carries a generated block mapping "
        "each bare path to its hub, and this refuses a push where that block "
        "has drifted from the departments on disk, so adding a department "
        "cannot quietly reintroduce a 404. /beauty/ is skipped on purpose: "
        "it is a real page at the bare path and a redirect would take it "
        "down.",
    ),
    (
        "Every ?v= stamp matches the file it stamps",
        ["python3", "scripts/stamp-assets.py", "--check"],
        "A stamp typed by hand is a promise to remember. On 22 Dec "
        "ebf-card.js and .css changed a dozen times while every page kept "
        "asking for '?v=20261222a', so browsers served themselves the "
        "morning's copy and MJ saw old discount tags and no coupons on a "
        "site where both had shipped hours before. Nothing was wrong with "
        "the code; his browser was not asking for it.",
    ),
    (
        "The committed category tree is what its generator produces",
        ["python3", "scripts/check-generated-tree.py"],
        "399 shelves were written straight into data/category-tree.json on 22 "
        "Dec. That file is an OUTPUT of scripts/category_tree.py, so two things "
        "were true at once: anything importing the module saw 224 shelves "
        "instead of 623 -- which is why the nightly Amazon top-up worked 148 "
        "shelves, reported success every night, and left the 402 that MJ's 113 "
        "gold pictures belong to empty -- and one run of that script would have "
        "deleted all 399 without a word. The module now absorbs what the JSON "
        "holds; this is what keeps the two halves agreeing. Proved by disabling "
        "the absorb step: the check goes red and names all 400.",
    ),
    (
        "Every page stamps the shared files it loads",
        ["python3", "scripts/check-assets-stamped.py"],
        "24 Dec, hours after fixing six scripts frozen in every returning "
        "visitor's browser AND making the stamper discover every js and css "
        "file automatically, I added js/everyday.js to the home page as "
        "<script src=\"/js/everyday.js\"> -- with no ?v= at all. The stamper "
        "REWRITES an existing stamp; it cannot add one that was never there. "
        "So the new file was discovered, hashed, reported as covered, and "
        "still shipped with no cache-busting at all. Running this check for "
        "the first time also found /js/cookie-consent.js unstamped on every "
        "deal page the site builds, and three more on hq.html. "
        "stamp-assets.py --check asks whether the stamps that exist are "
        "right; this asks whether one is missing.",
    ),
    (
        "No store has silently dropped out of the catalogue",
        ["python3", "scripts/check-store-floors.py"],
        "23 Dec 23:48: a GEEKBUYING refresh deleted 157 DIECAST deal pages. "
        "Every store's refresh runs the same full rebuild, and "
        "build-deal-pages.py removes the page of any product no longer in "
        "the catalogue, so whichever store refreshes last decides what the "
        "whole site contains. That is safe only while every other store's "
        "feed file is on disk and complete -- and a feed file that is merely "
        "ABSENT is reported '(absent)' and skipped. Corel has 20 products: it "
        "could vanish entirely, every Corel deal page would be deleted, every "
        "shelf card pointing at one would break, and build-catalog's 30% "
        "global shrink guard would not move. MJ: 'every store every plugin we "
        "add it shouldn't be taken away from the other one'. Proved by "
        "deleting Corel from the catalogue: this goes red and names it.",
    ),
    (
        "Every live data file the browser reads has a job keeping it fresh",
        ["python3", "scripts/check-data-freshness.py"],
        "The coupon chips shipped on 22 Dec reading data/store-coupons.json, "
        "built by hand from one run of the importer, with nothing scheduled to "
        "rebuild it. js/ebf-card.js refuses a coupon file older than eight "
        "hours -- a withdrawn code vanishes from CJ's feed and shows up in no "
        "other way -- so the whole system was eight hours from switching "
        "itself off. No run would have failed and nothing would have errored; "
        "the chips would simply have stopped appearing. A file carrying a "
        "'built' stamp is declaring itself perishable, and perishable data "
        "without a cron can only ever go stale.",
    ),
    (
        "No workflow writes a run log into the working tree",
        ["python3", "scripts/check-no-run-logs.py"],
        "Every `amazon shelf check` failure on 21-22 Dec was `| tee shelf.txt` "
        "at the repo root: the next step's `git add -A` put the log in the "
        "commit, and publish.sh refused to yield on a rebase conflict rather "
        "than destroy a file a refresh never writes. The work was finished and "
        "correct each time; the run died holding a log. Four scheduled "
        "failures, four emails, one line of YAML.",
    ),
    (
        "Amazon products go on a shelf we already have, or on none at all",
        ["python3", "scripts/test_place_amazon.py"],
        "A wrong shelf is worse than no shelf. This proves a bundle Amazon "
        "files in two departments at once is held rather than guessed, that "
        "nothing is ever placed on a shelf the tree does not have, and that a "
        "failed Amazon fetch cannot blank the placement file.",
    ),
]

# Checked with git status rather than a script. Scoped on purpose: these
# directories are a pure function of the committed catalogue, so a difference
# here is always a real uncommitted page.
#
# data/ stays out of scope. type-index.json carries a build timestamp and
# type-empty-since.json carries today's date, so both move on every run for
# reasons that are not faults. A gate that goes red on every push gets
# ignored, and an ignored gate protects nothing (bug register, Class H).
# data/ is covered at run time instead, by check-all-committed.py, and by
# both refresh workflows staging the whole folder.
DIRTY_SCOPE = ["type", "compare", "sitemap*.xml"]


def run(label, cmd, why, number, total):
    print("\n[%d/%d] %s" % (number, total, label))
    print("      $ %s" % " ".join(cmd))
    began = time.time()
    done = subprocess.run(cmd, capture_output=True, text=True)
    took = time.time() - began
    tail = (done.stdout or "").strip().splitlines()
    for line in tail[-6:]:
        print("      | " + line[:150])
    if done.returncode != 0:
        err = (done.stderr or "").strip().splitlines()
        for line in err[-10:]:
            print("      ! " + line[:150])
        print("      FAILED in %.1fs -- %s" % (took, why))
        return False
    print("      ok (%.1fs)" % took)
    return True


def main():
    total = len(STEPS) + 1
    print("=" * 64)
    print("GATE -- nothing ships until every line below is ok")
    print("=" * 64)

    for i, (label, cmd, why) in enumerate(STEPS, 1):
        if not run(label, cmd, why, i, total):
            print("\nGATE RED. Do not push.")
            return 1

    # The last check has to come after the rebuilds above, because it asks
    # what those rebuilds changed.
    print("\n[%d/%d] Every generated page is actually committed" % (total, total))
    # What this must catch: a page the rebuild wrote that nobody will commit.
    # STAGED is not that. A staged file is committed by the very next command
    # ship.sh runs, and ship.sh stages BEFORE running the gate on purpose, so
    # that the rebuild inside the gate can be judged against work that is
    # actually going in.
    #
    # `git status --porcelain` reports staged and unstaged alike, so reading
    # its output whole called a staged page uncommitted and went red on 106
    # legitimately staged type/ pages -- the same false red that made the
    # 22 Dec output confusing enough to push past. `diff --name-only` with no
    # --cached compares the WORKING TREE against the index, which is exactly
    # the question: what did the rebuild just change that is not staged?
    #
    # So a rebuild that rewrites a page after staging still fails here, which
    # is the 3-4 Dec bug this check exists for, while a page staged by the
    # publish about to happen does not.
    done = subprocess.run(
        ["git", "diff", "--name-only", "--"] + DIRTY_SCOPE,
        capture_output=True, text=True,
    )
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--"] + DIRTY_SCOPE,
        capture_output=True, text=True,
    )
    dirty = "\n".join(
        p for p in ((done.stdout or "") + (untracked.stdout or "")).splitlines()
        if p.strip()
    ).strip()
    if dirty:
        print("      ! the rebuild changed files this branch has not committed:")
        for line in dirty.splitlines()[:25]:
            print("      !   " + line)
        extra = len(dirty.splitlines()) - 25
        if extra > 0:
            print("      !   ... and %d more" % extra)
        print("      FAILED -- this is the 3-4 Dec bug exactly: built on every")
        print("      run, staged by nobody, stale on the site with nothing")
        print("      saying so. Commit these, or fix the builder that moved")
        print("      them for no reason.")
        print("\nGATE RED. Do not push.")
        return 1
    print("      ok (nothing uncommitted)")

    print("\n" + "=" * 64)
    print("GATE GREEN. Safe to push.")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Every stocked subcategory gets a browse chip. No exceptions, no hand-edits.

THE BUG THIS FIXES, found 8 Dec by measuring rather than reading

js/catalog.js lists the subcategories each department offers as browse chips.
categories.html already hides a chip with no stock behind it:

    const subs = c.subs.filter(s => (g[s]||[]).length);

so a chip for an empty shelf costs nothing. The failure runs the other way.
A subcategory that holds products but is NOT in that list gets no chip at
all, and no amount of stock will make one appear. It is unreachable by
browsing -- findable only by search or by a link somebody already has.

Water Filters proved it on the day it was built: 252 real Waterdrop products,
live on the site, invisible in the category browser. Nobody would have
noticed for weeks, because the department page itself looked fine.

WHY A SCRIPT AND NOT A ONE-LINE EDIT

Adding "Water Filters" by hand fixes today and nothing else. Every store we
connect from here brings subcategories this list has never heard of, and each
one would arrive invisible in exactly the same silent way. So the list is
synced from the two things that actually know: the tree, for the names and
their order, and the live catalogue, for what has stock.

WHAT IT WILL NOT DO

It only ever adds. A chip already in the list stays, even if the tree has
never heard of it and even if it has no stock today -- those cost nothing
(the page hides them) and removing one is how you quietly break a link
somebody saved. Nothing in this file is allowed to take a shelf away.
"""
import json
import pathlib
import datetime
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import category_tree  # noqa: E402

JS = ROOT / "js" / "catalog.js"
HEAD = "window.EBF_CATALOG = "


def _file(name):
    """The filename build-sub-collage.py writes for a subcategory."""
    out = name.lower().replace("&", "and")
    out = "".join(ch if ch.isalnum() else "-" for ch in out)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")


def load():
    text = JS.read_text(encoding="utf-8")
    start = text.index(HEAD) + len(HEAD)
    end = text.index("\n};", start) + 2
    return text, start, end, json.loads(text[start:end])


def bump_cache_version():
    """Give js/catalog.js a new ?v= stamp whenever its contents change.

    Found 20 Dec. Five dead tile paths were removed from catalog.js, the
    file on the server was correct, and every shopper still got the broken
    one: search.html asked for catalog.js?v=67ea219b, the version string
    had not moved, and the CDN happily served its cached copy. The fix was
    live and unreachable.

    This is the same fault the Gift Planner hit on 10 Dec, where the note
    reads "last time this was fixed the browser kept serving the old file,
    so the fix never arrived". Remembering to bump it by hand is what
    failed twice, so it is not a thing to remember any more.
    """
    # Was a date plus four hex of sha1, which stamp-assets.py reads as stale
    # and rewrites -- the two then undid each other daily. One definition now,
    # in asset_stamp, and it is taken HERE, after catalog.js has been written,
    # so it describes the file that actually ships.
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import asset_stamp
    stamp = asset_stamp.stamp_bytes(JS.read_bytes())
    changed = []
    for name in ("index.html", "categories.html", "search.html"):
        f = ROOT / name
        if not f.exists():
            continue
        txt = f.read_text(encoding="utf-8")
        new = re.sub(r"catalog\.js\?v=[0-9a-z]+", "catalog.js?v=" + stamp, txt)
        if new != txt:
            f.write_text(new, encoding="utf-8")
            changed.append(name)
    return changed


def main():
    # --check is what the gate runs: it reports and fails rather than fixing,
    # so a sync that was never run cannot ride along in somebody's push.
    check_only = "--check" in sys.argv
    text, start, end, data = load()
    cat = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))

    stocked = {}
    for p in cat:
        d = (p.get("category") or "").strip()
        s = (p.get("subcategory") or "").strip()
        if d and s:
            stocked.setdefault(d, {})
            stocked[d][s] = stocked[d].get(s, 0) + 1

    depts, _ = category_tree.index()
    added, missing_dept, tiled, registered = [], [], [], []
    dropped = []
    banners = []

    for c in data.get("cats", []):
        slug = c.get("slug")

        # The department's own banner, registered the same way the shelf
        # tiles are: if the picture is on disk, point at it.
        #
        # This block sits ABOVE the "no stock, skip" line on purpose. A
        # department tile is drawn whether or not the department currently
        # holds stock, so its picture has to be registered on the same
        # terms -- put below that line, an empty department would keep a
        # blank tile for as long as it stayed empty.
        #
        # Nothing registered these before today, which is how four
        # departments came to have no picture at all. home-improvement,
        # mens-grooming and outdoors were added to this file on 9 Dec to
        # fix their pages rendering "0 available", and nobody supplied
        # their artwork; gift-cards was added on 13 Dec with the same gap.
        # On the homepage that produced a literal src="/" and a broken
        # image icon on the live site. Registering it from the filesystem
        # means the next department is fixed by dropping a file in, not by
        # remembering to hand-edit this one.
        if not c.get("img"):
            rel = "assets/categories/dept/%s.jpg" % slug
            if (ROOT / rel).exists():
                c["img"] = rel
                banners.append((slug, rel))

        have = list(c.get("subs") or [])
        mine = stocked.get(slug, {})
        if not mine:
            continue
        # Tree order first, so the row reads the way the tree was written
        # rather than the order products happened to arrive in.
        order = [s["name"] for s in depts.get(slug, {}).get("subcategories", [])]
        for name in order + sorted(mine):
            if name in mine and name not in have:
                have.append(name)
                added.append((slug, name, mine[name]))
        c["subs"] = have

        # A tile that exists but is not registered is the same waste as a
        # shelf with no chip: build-sub-collage.py wrote the Water Filters
        # tile from three real Waterdrop photos, and the chip showed a
        # fallback product thumbnail instead because nothing pointed at it.
        imgs = c.setdefault("subImg", {})

        # ...and the other half of that: a tile that is REGISTERED but whose
        # file is gone renders as a broken image on every chip of that
        # department. Found 20 Dec, by MJ, who said none of the subcategories
        # were working -- five Electronics tiles I had deleted were still
        # listed here, because this pass only ever added and never removed.
        for name, rel in list(imgs.items()):
            if not (ROOT / rel).exists():
                del imgs[name]
                dropped.append((slug, name, rel))

        for name in have:
            if name in imgs:
                continue
            rel = "assets/categories/sub/%s--%s.jpg" % (slug, _file(name))
            if (ROOT / rel).exists():
                imgs[name] = rel
                tiled.append((slug, name, rel))

    if dropped:
        print("dropped %d tile(s) whose image no longer exists, so the chip"
              % len(dropped))
        print("falls back to a product photo instead of a broken image:")
        for slug, name, rel in dropped:
            print("   %-18s %-28s %s" % (slug, name, rel))

    known = {c.get("slug") for c in data.get("cats", [])}
    for d in stocked:
        if d not in known:
            missing_dept.append((d, sum(stocked[d].values())))

    # A WHOLE DEPARTMENT can be missing, not just a chip, and that is worse.
    #
    # Found 9 Dec by measuring: the tree defined 33 departments and this file
    # listed 32. `outdoors`, `home-improvement` and `mens-grooming` were in
    # the tree, on the category tree's 22 shelves, and in every partner-door
    # band -- and unreachable. search.html accepts ?cat= only for a slug in
    # this list, so those pages rendered "All deals, 0 available" with no
    # department chip at all. The loop above could never catch it either: it
    # reads the catalogue, and a department with no catalogue stock is
    # exactly the one that goes missing.
    #
    # Registered with name and shelves only -- no `img` and no `ico` here,
    # because a department is made browsable the moment the tree gains it and
    # its artwork may not exist yet.
    #
    # It used to say there was no real photograph for these departments and
    # leave it there. That was true when it was written and stopped being
    # true without anyone noticing, which is how home-improvement,
    # mens-grooming and outdoors sat pictureless from 9 Dec until MJ
    # screenshotted the broken images on 13 Dec. The banner block at the top
    # of the loop above now picks a department's picture up from disk on the
    # next run, so this stays a gap only until somebody adds the file.
    for dept in category_tree.TREE:
        if dept.get("hidden") or dept["slug"] in known:
            continue
        data["cats"].append({
            "slug": dept["slug"],
            "name": dept["name"],
            "subs": [s["name"] for s in dept.get("subcategories", [])],
        })
        registered.append((dept["slug"], dept["name"],
                           len(dept.get("subcategories", []))))

    if banners and not check_only:
        print("registered %d department banner(s) that existed on disk but "
              "nothing pointed at:" % len(banners))
        for slug, rel in banners:
            print("   %-20s %s" % (slug, rel))
        print()
    elif banners and check_only:
        print("These departments have a banner image on disk that nothing")
        print("points at, so their tile renders with no picture:")
        for slug, rel in banners:
            print("   %-20s %s" % (slug, rel))
        print("\nRun: python3 scripts/sync-catalog-js.py")

    if tiled and not check_only:
        print("registered %d tile(s) that existed but nothing pointed at:"
              % len(tiled))
        for slug, name, rel in tiled:
            print("   %-18s %-28s %s" % (slug, name, rel))

    if dropped and check_only:
        print("These subcategories point at a tile image that is not on disk,")
        print("so every one of their chips renders as a broken image:")
        for slug, name, rel in dropped:
            print("   %-18s %-28s %s" % (slug, name, rel))
        print()
        print("Run: python3 scripts/sync-catalog-js.py")
        return 1

    if (added or tiled) and check_only and not added:
        print("These subcategories have a tile image on disk that nothing")
        print("points at, so the chip shows a fallback thumbnail instead:")
        for slug, name, rel in tiled:
            print("   %-18s %-28s %s" % (slug, name, rel))
        print("\nRun: python3 scripts/sync-catalog-js.py")
        return 1

    if registered:
        print("These departments are in the tree but were not browsable, so"
              " every shelf under them was unreachable:")
        for slug, name, n in registered:
            print("   %-20s %-28s %2d shelves" % (slug, name, n))
        if check_only:
            print("\nRun: python3 scripts/sync-catalog-js.py")
            return 1

    if not check_only:
        bumped = bump_cache_version()
        if bumped:
            print("bumped catalog.js ?v= in %s -- the stamp now matches the"
                  % ", ".join(bumped))
            print("file's contents, so a changed file always reaches browsers.")

    if added or tiled or registered or banners or dropped:
        if check_only:
            print("These subcategories hold products but have no browse chip,")
            print("so nobody can reach them by browsing:")
            for slug, name, n in added:
                print("   %-20s %-32s %5d products" % (slug, name, n))
            print("\nRun: python3 scripts/sync-catalog-js.py")
            return 1
        body = json.dumps(data, indent=1, ensure_ascii=False)
        JS.write_text(text[:start] + body + text[end:], encoding="utf-8")
        print("wrote js/catalog.js: %d department(s), %d browse chip(s)"
              % (len(registered), len(added)))
        for slug, name, n in added:
            print("   %-20s %-32s %5d products" % (slug, name, n))
    else:
        print("every stocked subcategory already has a browse chip")

    if missing_dept:
        print("::warning::department(s) with stock and no browse entry at all:")
        for d, n in missing_dept:
            print("   %-20s %5d products" % (d, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())

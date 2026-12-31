#!/usr/bin/env python3
"""The jobs that share data/amazon-asins.json must not undo each other.

No network. Uses the real scripts against stand-in rows and a throwaway repo.
"""
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def script(name):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), ROOT / "scripts" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def row(asin, dept="home", sub="Lamps"):
    return {"asin": asin, "category": dept, **({"subcategory": sub} if sub else {})}


def test_merge_keeps_both_sides():
    merge = script("merge-amazon-seed").merge
    base = [row("A"), row("B"), row("C")]
    mine = [row("A", sub="Desks"), row("B"), row("D")]      # moved A, retired C, found D
    latest = [row("A"), row("B", sub="Rugs"), row("C"), row("E", sub=None)]
    got = {r["asin"]: r.get("subcategory") for r in merge(base, mine, latest)}
    assert got == {"A": "Desks", "B": "Rugs", "D": "Lamps", "E": None}, got


def test_merge_in_a_real_race():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        for who in ("AUTHOR", "COMMITTER"):
            env["GIT_%s_NAME" % who], env["GIT_%s_EMAIL" % who] = "t", "t@example.com"

        def git(where, *a):
            subprocess.run(["git", *a], cwd=where, check=True, env=env, capture_output=True)

        def put(where, rows):
            (where / "data/amazon-asins.json").write_text(json.dumps({"asins": rows}, indent=1))

        first = tmp / "first"
        (first / "data").mkdir(parents=True)
        (first / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/merge-amazon-seed.py", first / "scripts")
        put(first, [row("A"), row("B")])
        git(first, "init", "-b", "main")
        git(first, "add", "-A")
        git(first, "commit", "-m", "one")
        # Depth 1, as actions/checkout does it.
        git(tmp, "clone", "--depth", "1", first.as_uri(), "job")
        job = tmp / "job"
        put(first, [row("A"), row("B"), row("C")])
        git(first, "commit", "-am", "someone else publishes")
        put(job, [row("A", sub="Desks"), row("B")])
        subprocess.run([sys.executable, "scripts/merge-amazon-seed.py"], cwd=job,
                       check=True, env=env, capture_output=True)
        doc = json.loads((job / "data/amazon-asins.json").read_text())
        assert {r["asin"]: r["subcategory"] for r in doc["asins"]} == {
            "A": "Desks", "B": "Lamps", "C": "Lamps"}, doc
        git(job, "commit", "-am", "the job's work")
        git(job, "push", "origin", "HEAD:refs/heads/check")   # fast-forward of main
        subprocess.run(["git", "merge-base", "--is-ancestor", "main", "check"],
                       cwd=first, check=True, env=env)


def test_topup_saves_beside_a_product_with_no_shelf():
    mod = script("fetch-amazon-all")
    with tempfile.TemporaryDirectory() as tmp:
        mod.ROOT = pathlib.Path(tmp)
        mod.OUT = mod.ROOT / "seed.json"
        mod.OUT.write_text(json.dumps({"asins": [row("A", sub=None), row("B")]}))
        mod.write({"C": row("C")}, 1, 1, 1, time.time())
        assert {r["asin"] for r in json.loads(mod.OUT.read_text())["asins"]} == {"A", "B", "C"}


def test_topup_workflow_is_not_put_off_by_discovery():
    text = (ROOT / ".github/workflows/amazon-topup.yml").read_text()
    assert "git log -1 --format=%ct --grep='^Top up Amazon deals'" in text
    assert re.search(r'publish\.sh\s+(\\\s*)?"Top up Amazon deals', text), \
        "the top-up's commit message no longer matches what its guard looks for"
    assert 'and a.get("subcategory")' not in text


def test_shelf_check_places_products_with_no_shelf():
    mod = script("check-amazon-shelves")
    with tempfile.TemporaryDirectory() as tmp:
        mod.ROOT = pathlib.Path(tmp)
        mod.ASINS, mod.REVIEW, mod.CACHE = (mod.ROOT / n for n in ("a", "r", "c"))
        mod.ASINS.write_text(json.dumps({"asins": [
            row("A"), row("B"), row("C"), row("N", sub=None), row("X", sub=None)]}))
        mod.CACHE.write_text(json.dumps(
            {"A": "Lamp", "B": "Lamp", "C": "Lamp", "N": "Lamp", "X": "Unknown"}))
        argv, sys.argv = sys.argv, ["x", "--apply", "--learn-only"]
        try:
            mod.main()
        finally:
            sys.argv = argv
        got = {r["asin"]: r.get("subcategory") for r in json.loads(mod.ASINS.read_text())["asins"]}
        assert got["N"] == "Lamps" and got["X"] is None, got


def test_one_job_cannot_spend_the_whole_allowance():
    import amazon_budget
    b = amazon_budget.Budget("shelf-check")
    b.shared = False
    most = amazon_budget.MOST_PER_RUN["shelf-check"]
    assert sum(b.spend() for _ in range(most + 50)) == most
    free = amazon_budget.Budget("partner-prices")
    free.shared = False
    assert all(free.spend() for _ in range(most + 50))


def test_shelf_check_reaches_every_shelf_in_turn():
    mod = script("check-amazon-shelves")
    rows = [row("P%03d" % i, sub="S%02d" % (i // 5)) for i in range(100)] + [row("N", sub=None)]
    reached = set()
    for day in range(20000, 20006):              # 2 calls = 20 products a night
        order = mod.in_turn(rows, 2, day)
        assert sorted(r["asin"] for r in order) == sorted(r["asin"] for r in rows)
        assert order[0]["asin"] == "N", "a product on no page must be asked about first"
        reached |= {r["asin"] for r in order[:20]}
    assert len(reached) == len(rows), len(reached)


def test_discovery_uses_the_real_shelf_name():
    mod = script("discover-amazon")
    rows = [row("A", "auto", "Dash-Mounted Holders"), row("B", "auto", "Dash Mounted Holders"),
            row("C", "auto", "Dash Mounted Holders"), row("D", "auto", None)]
    names = mod.shelf_names(rows)
    assert names[("auto", "dash-mounted-holders")] == "Dash-Mounted Holders"
    assert mod.fix_names(rows, names) == 2
    assert rows[3] == row("D", "auto", None)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("  ok   " + name)

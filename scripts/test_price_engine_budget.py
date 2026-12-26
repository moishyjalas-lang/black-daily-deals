#!/usr/bin/env python3
"""The hot shelves must not crowd the rest of the catalogue out of its price.

Runs the real pickIds() out of the price engine: first on small cases, then
over three simulated days of the largest catalogue the top-up may build. A product unread for 23
hours is hidden from the site, so the number that matters is how many are.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ENGINE = (Path(__file__).resolve().parent.parent
          / "supabase" / "functions" / "price-engine" / "index.ts")
TOPUP = Path(__file__).resolve().parent / "fetch-amazon-all.py"

SIM = r"""
const eq = (name, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want))
    bad.push(`${name}: got ${JSON.stringify(got)}, wanted ${JSON.stringify(want)}`);
};
const bad = [];
eq("nothing expiring: hot goes first", pickIds(["h1","h2"], [], ["r1","r2"], 3, 1), ["h1","h2","r1"]);
eq("expiring ids hold hot to its minimum", pickIds(["h1","h2","h3"], ["e1","e2","e3"], ["e1","e2","e3"], 3, 1), ["h1","e1","e2"]);
eq("an id in both lists is read once", pickIds(["a","b"], ["a"], ["a","c"], 4, 1), ["a","b","c"]);
eq("no hot ids: expiring fills the run", pickIds([], ["e1","e2"], ["e1","e2","r1"], 2, 1), ["e1","e2"]);

// A full catalogue, about 38% of it past 23 hours as on 25 Dec, 700 hot.
const HOT = 700, H = 60;
const last = Array.from({ length: N }, (_, i) => -((i * 7919) % N) / N * 37 * H);
let hidden = 0, worstHot = 0;
for (let t = 0; t < 72 * H; t += 5) {
  const order = last.map((_, i) => i).sort((a, b) => last[a] - last[b]);
  const due = order.filter((i) => t - last[i] >= 7 * H).slice(0, ROOM);
  const hot = order.filter((i) => i < HOT && t - last[i] >= H);
  const exp = due.filter((i) => t - last[i] >= EXPIRING * H);
  for (const i of pickIds(hot, exp, due, ROOM, HOTMIN)) last[i] = t;
  if (t >= 48 * H) {
    hidden = Math.max(hidden, last.filter((x) => t - x >= TTL * H).length);
    for (let i = 0; i < HOT; i++) worstHot = Math.max(worstHot, (t - last[i]) / H);
  }
}
console.log(JSON.stringify({ bad, hidden, worstHot }));
"""


def main() -> int:
    src = ENGINE.read_text(encoding="utf-8")
    start = src.index("function pickIds")
    fn = src[start:src.index("\n}\n", start) + 3]
    fn = re.sub(r": (?:string\[\]|number)", "", fn)     # plain JS for node

    def num(name):
        return int(re.search(rf"^  {name}: (\d+),", src, re.M).group(1))

    cap = re.search(r"^MAX_CATALOGUE = (\d+)$",
                    TOPUP.read_text(encoding="utf-8"), re.M).group(1)
    consts = (f"const N = {cap}, ROOM = {num('batch') * num('maxBatches')}, "
              f"TTL = {num('ttlHours')}, EXPIRING = {num('expiringHours')}, "
              f"HOTMIN = {num('hotMin')};\n")
    out = subprocess.run(["node", "-e", fn + consts + SIM],
                         capture_output=True, text=True)
    if out.returncode:
        print("node could not run pickIds:", out.stderr[:400])
        return 1
    got = json.loads(out.stdout)
    print(f"with {cap} products, after two days: at most {got['hidden']} products hidden for want of "
          f"a price; a hot product waits at most {got['worstHot']:.1f} h")
    bad = got["bad"]
    if got["hidden"] > 300:
        bad.append(f"{got['hidden']} products still hidden after two days")
    if got["worstHot"] > 6:
        bad.append(f"a hot product waited {got['worstHot']:.1f} h")
    for b in bad:
        print("FAIL", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Build /posts/hub/ - one button per group that copies the picture AND the post.

MJ, repeatedly and finally on 4 Dec 2026: "We need to have a one button, a copy,
then a link to that group, which means it needs to be able to take the picture
and the post. That's the priority."

This page is that button, and it has to live here rather than in the chat.
Two things were tried first and both were proved impossible, by testing rather
than by guessing:

  * A panel inside the Claude chat. MJ pressed it and got
    "Failed to execute write on clipboard: write permission denied".
    The chat sandbox is not allowed to touch the clipboard at all, not even
    for plain text.

  * A published Claude artifact. Its content security policy is
    connect-src 'self' blob: fonts.googleapis.com fonts.gstatic.com,
    and no declarable capability opens it, so it can never read
    blackfridaydealseveryday.com. Checked by rendering one and reading the
    console.

On our own site both problems disappear: the page, the posts and the pictures
are all the same origin, so the picture can be put on the clipboard with the
words in a single write, and the group link sits right next to it.

Reads   data/briefing.json      today's posts, already price-checked
        data/post-groups.json   where MJ posts by hand
Writes  posts/hub/index.html

Not linked from anywhere and kept out of the sitemap: it is a working tool for
one person, not a page for shoppers.
"""

from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIEFING = ROOT / "data" / "briefing.json"
GROUPS = ROOT / "data" / "post-groups.json"
OUT_DIR = ROOT / "posts" / "hub"
OUT = OUT_DIR / "index.html"

# Which written body to hand each platform. Facebook groups take a clickable
# link so they get the longer wording; X gets the one that fits in 280.
BODY_FOR = {"x": "x", "facebook": "facebook_group", "reddit": "facebook_group",
            "telegram": "facebook_group", "discord": "facebook_group",
            "whatsapp": "facebook_group", "threads": "x"}

# Platforms whose composer can be opened already filled in, so no paste is
# needed at all. Researched 4 Dec 2026, see claude/one-click-posting-links.md.
PREFILL = {
    "x": "https://x.com/intent/tweet?text={text}",
    "threads": "https://www.threads.com/intent/post?text={text}",
}


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def main() -> None:
    if not BRIEFING.exists():
        raise SystemExit(f"no briefing at {BRIEFING} - run build-briefing.py first")
    brief = json.loads(BRIEFING.read_text())
    drafts = [d for d in brief.get("drafts", []) if d.get("body")]
    if not drafts:
        raise SystemExit("the briefing has no drafts - refusing to publish an empty hub")

    groups = []
    if GROUPS.exists():
        groups = [g for g in json.loads(GROUPS.read_text()).get("groups", [])
                  if g.get("status") == "allowed" and g.get("url") and g.get("name")]

    # one entry per deal, carrying every platform's wording and its picture
    deals: dict = {}
    for d in drafts:
        key = d.get("deal_id")
        slot = deals.setdefault(key, {"bodies": {}, "img": "", "target": ""})
        slot["bodies"][d.get("site_key")] = d["body"]
        if d.get("site_key") == "x" and d.get("image_url"):
            slot["img"] = d["image_url"]
        if not slot["img"] and d.get("image_url"):
            slot["img"] = d["image_url"]
        if not slot["target"] and d.get("target_url"):
            slot["target"] = d["target_url"]
        if not slot.get("title"):
            slot["title"] = d["body"].split(" — ")[0].split(" is down to ")[0][:70]

    payload = {
        "date": brief.get("date"),
        "today": dt.date.today().isoformat(),
        "groups": groups,
        "bodyFor": BODY_FOR,
        "prefill": PREFILL,
        "deals": [
            {"title": v.get("title", ""), "img": v["img"], "target": v["target"],
             "bodies": v["bodies"]}
            for v in deals.values()
        ],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT.write_text(PAGE.replace("/*DATA*/", json.dumps(payload, ensure_ascii=False)),
                   encoding="utf-8")
    print(f"posting hub: {len(payload['deals'])} deals x {len(groups)} group(s) "
          f"-> {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Posting hub</title>
<style>
:root{--gold:#d5a047;--ink:#141414;--paper:#f6f5f3;--line:#e3e0da;--muted:#6a6a6a;--green:#1a7f37}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
header{background:var(--ink);color:#fff;padding:16px 20px}
.brand{font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--gold);font-weight:700}
h1{margin:4px 0 0;font-size:20px}
.sub{color:#b9b4ab;font-size:13px;margin-top:3px}
.wrap{max-width:820px;margin:0 auto;padding:16px 14px 60px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:14px}
.top{display:flex;gap:13px;align-items:flex-start}
.shot{width:150px;height:84px;object-fit:cover;border-radius:8px;border:1px solid var(--line);flex:0 0 150px;background:#eee}
.title{font-weight:700;font-size:15px;margin:0}
.body{white-space:pre-wrap;font-size:13px;color:#444;margin:8px 0 0;max-height:4.6em;overflow:hidden}
.btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;border-top:1px solid #f0ede8;padding-top:12px}
button{font:inherit;font-weight:600;cursor:pointer;border-radius:8px;border:1px solid var(--line);background:#fff;padding:8px 13px;font-size:13px}
button:hover{border-color:#c9c4bb}
button:disabled{opacity:.55;cursor:default}
.go{background:var(--gold);border-color:#a07a2a;color:#1a1309}
.one{background:#eef6f1;border-color:#bcd9c9;color:#15543c}
.st{font-size:12.5px;color:var(--muted);margin-left:2px;align-self:center}
.ok{color:var(--green);font-weight:700}
.bad{color:#a32d2d;font-weight:700}
.note{background:#efece6;border-radius:8px;padding:11px 13px;font-size:13px;color:#56514a;margin-bottom:14px;line-height:1.55}
.warn{background:#fff4e2;border:1px solid #e9d4ab}
</style>
</head>
<body>
<header>
  <div class="brand">Everyday Black Friday</div>
  <h1>Posting hub</h1>
  <div class="sub" id="sub"></div>
</header>
<div class="wrap">
  <div id="stale"></div>
  <div class="note">
    <strong>Gold buttons</strong> put the picture and the post on your clipboard together, then open the place.
    Press <strong>Ctrl+V</strong> there.
    <strong>Green buttons</strong> open the composer already filled in &mdash; nothing to paste.
  </div>
  <div id="feed"></div>
</div>
<script>
var P = /*DATA*/;

function esc(s){var d=document.createElement("div");d.textContent=s==null?"":s;return d.innerHTML;}

/* The picture is loaded as an <img> and drawn to a canvas rather than fetched.
   Same origin, so the canvas is clean and toBlob gives a real PNG. */
function pictureBlob(url){
  return new Promise(function(res,rej){
    var im=new Image();
    im.onload=function(){
      try{
        var c=document.createElement("canvas");
        c.width=im.naturalWidth;c.height=im.naturalHeight;
        c.getContext("2d").drawImage(im,0,0);
        c.toBlob(function(b){b?res(b):rej(new Error("canvas was empty"));},"image/png");
      }catch(e){rej(e);}
    };
    im.onerror=function(){rej(new Error("picture would not load"));};
    im.src=url;
  });
}

/* Both kinds go on in ONE write. ClipboardItem takes the pending picture as a
   promise on purpose: awaiting it first would end the user gesture and Chrome
   would refuse. The tab is opened after the write, never before, because
   Chrome will not write to the clipboard of a page that has lost focus. */
function copyBoth(text,img,open,btn,st){
  var label=btn.textContent;btn.disabled=true;st.textContent="Copying…";
  var done=function(msg,cls){
    btn.disabled=false;btn.textContent=label;
    st.innerHTML='<span class="'+cls+'">'+msg+"</span>";
    if(open){window.open(open,"_blank","noopener");}
  };
  var txt=new Blob([text],{type:"text/plain"});
  if(img&&window.ClipboardItem&&navigator.clipboard&&navigator.clipboard.write){
    navigator.clipboard.write([new ClipboardItem({"text/plain":txt,"image/png":pictureBlob(img)})])
      .then(function(){done("Picture + post copied","ok");})
      .catch(function(e){
        navigator.clipboard.writeText(text)
          .then(function(){done("Words only — "+(e.message||e),"bad");})
          .catch(function(){btn.disabled=false;btn.textContent=label;st.innerHTML='<span class="bad">Nothing copied</span>';});
      });
    return;
  }
  navigator.clipboard.writeText(text)
    .then(function(){done("Words copied","ok");})
    .catch(function(){btn.disabled=false;btn.textContent=label;st.innerHTML='<span class="bad">Nothing copied</span>';});
}

document.getElementById("sub").textContent =
  P.deals.length + " deals · " + P.groups.length + " place(s) · written for " + (P.date||"unknown");

if(P.date && P.date !== P.today){
  document.getElementById("stale").innerHTML =
    '<div class="note warn"><strong>These posts are not from today.</strong> Written for ' +
    esc(P.date) + ", and today is " + esc(P.today) +
    ". Prices move — open the deal page and check before posting any of them.</div>";
}

var feed=document.getElementById("feed");
P.deals.forEach(function(d){
  var c=document.createElement("div");c.className="card";
  var top=document.createElement("div");top.className="top";
  if(d.img){var im=document.createElement("img");im.className="shot";im.src=d.img;im.alt="";im.loading="lazy";top.appendChild(im);}
  var meta=document.createElement("div");meta.style.cssText="flex:1;min-width:0";
  var t=document.createElement("p");t.className="title";t.textContent=d.title;
  var b=document.createElement("p");b.className="body";b.textContent=d.bodies.x||"";
  meta.appendChild(t);meta.appendChild(b);top.appendChild(meta);c.appendChild(top);

  var row=document.createElement("div");row.className="btns";

  Object.keys(P.prefill).forEach(function(pf){
    var body=d.bodies[P.bodyFor[pf]||"x"];
    if(!body) return;
    var bt=document.createElement("button");bt.className="one";
    bt.textContent="Open "+pf+" ready to post";
    bt.addEventListener("click",function(){
      window.open(P.prefill[pf].replace("{text}",encodeURIComponent(body)),"_blank","noopener");
    });
    row.appendChild(bt);
  });

  P.groups.forEach(function(g){
    var body=d.bodies[P.bodyFor[g.platform]||"facebook_group"]||d.bodies.x;
    if(!body) return;
    var bt=document.createElement("button");bt.className="go";
    bt.textContent="Copy + open "+g.name;
    var st=document.createElement("span");st.className="st";
    bt.addEventListener("click",function(){copyBoth(body,d.img,g.url,bt,st);});
    row.appendChild(bt);row.appendChild(st);
  });

  if(!P.groups.length){
    var s=document.createElement("span");s.className="st";
    s.textContent="No groups added yet — they go in data/post-groups.json.";
    row.appendChild(s);
  }

  c.appendChild(row);feed.appendChild(c);
});
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()

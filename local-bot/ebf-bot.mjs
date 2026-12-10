#!/usr/bin/env node
/**
 * EBF deal bot -- runs on MJ's own computer, not on GitHub.
 *
 * WHY IT LIVES HERE AND NOT IN A WORKFLOW
 * eBay refuses plain server-side requests (tested from the build container on
 * 29 Nov, still refused), and Banggood's Affiliate Data API answers 403 and
 * they have now said they will not switch it on. So nothing running on a
 * GitHub runner can see either store's pages. A real browser on a real
 * machine can, because that is an ordinary visit from an ordinary address.
 * That is the whole reason this is a local bot.
 *
 * WHAT IT DOES, EACH RUN
 *   1. CHECK   re-reads every pick already on the site and finds the dead ones
 *   2. COLLECT opens the deal pages in targets.json and ranks what it finds
 *   3. REPORT  sends both to the pick inbox; the next site refresh publishes
 *              the new picks and drops the dead ones
 *
 * WHAT IT DELIBERATELY DOES NOT DO
 *   - It never decides what is ALLOWED on the site. The site's own Python
 *     filters do that when a pick is published, so there is exactly one copy
 *     of the policy rules. This bot only finds and ranks.
 *   - It never invents a was-price. A saving is recorded only when the page
 *     itself shows a struck-through original. No original on the page means
 *     no discount claimed. That rule is not negotiable here.
 *   - It never deletes anything it could not read. A page that errors, times
 *     out or returns 5xx is left alone. A wrongly removed product is worse
 *     than one dead card for another day.
 *
 * RUN
 *   node ebf-bot.mjs              both passes
 *   node ebf-bot.mjs --check      liveness only
 *   node ebf-bot.mjs --collect    collecting only
 *   node ebf-bot.mjs --dry-run    do everything, send nothing
 *
 * TOKEN
 *   Read from token.txt beside this file, or the EBF_PICK_TOKEN environment
 *   variable. Same token the browser collector uses. Never committed.
 */

import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const INBOX = 'https://ncdmhmgkurfphdrjvhin.supabase.co/functions/v1/pick-inbox';
const PICKS_URL = 'https://www.blackfridaydealseveryday.com/data/ebay-picks.json';
const PROFILE = path.join(HERE, 'browser-profile');
const LOG = path.join(HERE, 'bot.log');

const args = process.argv.slice(2);
const DRY = args.includes('--dry-run');
const ONLY_CHECK = args.includes('--check');
const ONLY_COLLECT = args.includes('--collect');

const cfg = JSON.parse(fs.readFileSync(path.join(HERE, 'targets.json'), 'utf8'));

function log(msg) {
  const line = `${new Date().toISOString()}  ${msg}`;
  console.log(line);
  try { fs.appendFileSync(LOG, line + '\n'); } catch { /* logging is best effort */ }
}

function token() {
  if (process.env.EBF_PICK_TOKEN) return process.env.EBF_PICK_TOKEN.trim();
  const f = path.join(HERE, 'token.txt');
  if (fs.existsSync(f)) return fs.readFileSync(f, 'utf8').trim();
  return null;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* ---------------------------------------------------------------- reporting */

async function post(body) {
  if (DRY) { log(`DRY RUN, not sent: ${JSON.stringify(body).slice(0, 300)}`); return { dry: true }; }
  const t = token();
  if (!t) throw new Error('No pick token. Put it in token.txt beside this script.');
  const res = await fetch(INBOX, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-pick-token': t },
    body: JSON.stringify(body),
  });
  const parsed = await res.json().catch(() => ({}));
  if (res.status === 403) throw new Error('Pick token rejected (403). Replace token.txt.');
  if (!res.ok) throw new Error(`inbox http ${res.status} ${parsed.error || ''}`);
  return parsed;
}

/* -------------------------------------------------------------- the check pass
 * Three machine signals, read off the real page. Prose is useless here --
 * eBay's own 404 page carries the words "Buy It Now" in its recommendations,
 * so looking for buyable-sounding text marks a dead listing alive. Status,
 * og:type and JSON-LD availability are also language-independent.
 */
async function verdictEbay(page, id) {
  const url = `https://www.ebay.com/itm/${id}`;
  let status = 0;
  try {
    const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 25000 });
    status = resp ? resp.status() : 0;
  } catch {
    return 'unknown';
  }
  if (status === 404) return 'ended';
  if (status >= 500 || status === 0) return 'unknown';

  const read = await page.evaluate(() => {
    const og = document.querySelector('meta[property="og:type"]');
    let availability = null;
    for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
      const m = (s.textContent || '').match(/"availability"\s*:\s*"([^"]+)"/);
      if (m) { availability = m[1].split('/').pop(); break; }
    }
    return { ogType: og ? og.getAttribute('content') : null, availability };
  }).catch(() => null);

  if (!read) return 'unknown';
  if (read.availability && read.availability !== 'InStock') return 'ended';
  if (read.ogType === 'ebay-objects:item' && read.availability === 'InStock') return 'live';
  return 'unknown';
}

async function checkPass(ctx) {
  log('--- check pass: are the picks we show still live? ---');
  let picks;
  try {
    picks = await (await fetch(PICKS_URL)).json();
  } catch (e) {
    log(`could not read the published picks (${e.message}); skipping the check pass`);
    return;
  }
  log(`${picks.length} picks published`);

  const page = await ctx.newPage();
  const gap = cfg.ebay?.gap_ms ?? 2500;
  const dead = [];
  let live = 0, unknown = 0;

  for (let i = 0; i < picks.length; i++) {
    const id = picks[i]?.id;
    if (!id) continue;
    const v = await verdictEbay(page, id);
    if (v === 'ended') dead.push(String(id));
    else if (v === 'live') live++;
    else unknown++;
    if ((i + 1) % 25 === 0) {
      log(`  ${i + 1}/${picks.length} — live ${live}, ended ${dead.length}, unreadable ${unknown}`);
    }
    await sleep(gap);
  }
  await page.close();

  log(`check done — live ${live}, ended ${dead.length}, unreadable ${unknown} (left alone)`);

  for (let i = 0; i < dead.length; i += 500) {
    const r = await post({ ended: dead.slice(i, i + 500), source: 'ebay' });
    log(`  reported ${Math.min(500, dead.length - i)} ended; inbox marked ${r.marked ?? (r.dry ? 'DRY' : '?')}`);
  }
}

/* ------------------------------------------------------------ the collect pass
 * Reads a deal page the way a shopper sees it. The only prices recorded are
 * the ones actually printed on the page; a missing original means no saving is
 * claimed, which is the site's standing rule.
 */
async function scrape(page, url, maxItems) {
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 40000 });
  await page.waitForTimeout(2500);
  return page.evaluate((cap) => {
    const money = (s) => {
      if (!s) return null;
      const m = String(s).replace(/,/g, '').match(/(\d+(?:\.\d{1,2})?)/);
      return m ? parseFloat(m[1]) : null;
    };
    const out = [];
    const seen = new Set();
    const anchors = Array.from(document.querySelectorAll('a[href]'));

    for (const a of anchors) {
      if (out.length >= cap) break;
      const href = a.href || '';
      const ebayId = href.match(/\/itm\/(?:[^/]*\/)?(\d{9,})/);
      const bgId = href.match(/-p-(\d+)\.html/);
      if (!ebayId && !bgId) continue;
      const id = ebayId ? ebayId[1] : bgId[1];
      if (seen.has(id)) continue;

      /* Walk up to the card that holds this link, so price and title come
         from the same product rather than from a neighbour. */
      let card = a;
      for (let hop = 0; hop < 5 && card.parentElement; hop++) {
        card = card.parentElement;
        if (card.querySelector('img') && /\$|US\s?\$/.test(card.textContent || '')) break;
      }

      const img = card.querySelector('img');
      const title =
        (a.getAttribute('aria-label') || '').trim() ||
        (img && (img.getAttribute('alt') || '').trim()) ||
        (a.textContent || '').trim();
      if (!title || title.length < 8) continue;

      /* A struck-through or explicitly-labelled original is the ONLY thing
         accepted as a was-price. Nothing is inferred. */
      let original = null;
      const strike = card.querySelector(
        's, del, strike, [class*="strikethrough" i], [class*="original" i], [class*="was" i]'
      );
      if (strike) original = money(strike.textContent);

      /* The current price: the first money-looking node that is not the
         struck-through one. */
      let price = null;
      for (const el of card.querySelectorAll('*')) {
        if (el === strike || el.contains(strike)) continue;
        if (el.children.length) continue;
        const txt = (el.textContent || '').trim();
        if (!/^(US\s?)?\$\s?\d/.test(txt)) continue;
        const v = money(txt);
        if (v) { price = v; break; }
      }
      if (!price) continue;
      if (original && original <= price) original = null;

      seen.add(id);
      out.push({
        id,
        title: title.slice(0, 300),
        price,
        original,
        img: img ? (img.currentSrc || img.src || null) : null,
        url: href.split('?')[0],
      });
    }
    return out;
  }, maxItems);
}

function score(item, scoring) {
  let s = 0;
  if (item.original) {
    const pct = ((item.original - item.price) / item.original) * 100;
    if (pct < scoring.min_discount_pct) return -1;
    s += Math.min(pct, 80);
  } else {
    /* No was-price means no provable saving. Not rejected, but it cannot
       compete with a product whose discount the merchant actually published. */
    s += 5;
  }
  if (item.price < scoring.min_price || item.price > scoring.max_price) return -1;
  const hay = item.title.toLowerCase();
  if (scoring.preferred_brands.some((b) => hay.includes(b.toLowerCase()))) {
    s += scoring.brand_bonus;
  }
  return s;
}

async function collectPass(ctx) {
  log('--- collect pass: find the best deals ---');
  const scoring = cfg.scoring;
  const page = await ctx.newPage();
  const found = [];

  for (const store of ['ebay', 'banggood']) {
    const sc = cfg[store];
    if (!sc?.enabled) { log(`${store}: disabled in targets.json, skipped`); continue; }
    for (const target of sc.pages) {
      let items = [];
      try {
        items = await scrape(page, target.url, sc.max_per_page);
      } catch (e) {
        log(`  ${store} ${target.url} — could not read (${e.message.split('\n')[0]})`);
        await sleep(sc.gap_ms);
        continue;
      }
      const kept = items
        .map((it) => ({ ...it, store, category: target.category, _s: score(it, scoring) }))
        .filter((it) => it._s >= 0)
        .sort((a, b) => b._s - a._s);
      log(`  ${store} ${target.url} — ${items.length} seen, ${kept.length} worth keeping`);
      found.push(...kept);
      await sleep(sc.gap_ms);
    }
  }
  await page.close();

  const byId = new Map();
  for (const it of found) if (!byId.has(it.id)) byId.set(it.id, it);
  const rows = [...byId.values()].sort((a, b) => b._s - a._s);

  const withWas = rows.filter((r) => r.original).length;
  log(`collected ${rows.length} distinct products; ${withWas} carry a real was-price from the merchant`);
  if (!rows.length) return;

  const payload = rows.map((r) => ({
    item_id: r.id,
    title: r.title,
    price: r.price,
    original_price: r.original,
    image_url: r.img,
    url: r.url,
    store: r.store,
    category: r.category,
  }));

  for (let i = 0; i < payload.length; i += 200) {
    const r = await post({ rows: payload.slice(i, i + 200), from: 'ebf-bot local' });
    log(`  sent ${Math.min(200, payload.length - i)} rows; inbox took ${r.added ?? r.marked ?? (r.dry ? 'DRY' : '?')}`);
  }
}

/* -------------------------------------------------------------------- driver */

async function main() {
  log(`=== ebf-bot start${DRY ? ' (DRY RUN)' : ''} ===`);
  if (!DRY && !token()) {
    log('No pick token found. Put the collector token in token.txt beside this script, then run again.');
    process.exit(2);
  }

  const ctx = await chromium.launchPersistentContext(PROFILE, {
    headless: false,
    viewport: { width: 1380, height: 900 },
    args: ['--disable-blink-features=AutomationControlled'],
  });

  try {
    if (!ONLY_COLLECT) await checkPass(ctx);
    if (!ONLY_CHECK) await collectPass(ctx);
  } finally {
    await ctx.close();
  }
  log('=== ebf-bot done ===');
}

main().catch((e) => { log(`FAILED: ${e.stack || e.message}`); process.exit(1); });

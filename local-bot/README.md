# EBF deal bot

Runs on your own computer. Finds the best eBay and Banggood deals, puts them
on the site, and takes down anything that has ended.

## Why it is here and not on GitHub

eBay refuses plain server-side requests, and Banggood's API answers 403 and
they have said they will not switch it on. A GitHub job cannot see either
store's pages, so it would fail on every run. A real browser on your own
machine can see them, because that is an ordinary visit.

## Setup, once

1. Put your pick token in a file called `token.txt` in this folder. It is the
   same token the browser collector asks for. Nothing else goes in that file.
2. Double-click `run-bot.cmd`. The first run installs Playwright by itself,
   which takes a few minutes. Later runs skip that.

## First run should be a dry run

Open a command window in this folder and run:

    run-bot.cmd --dry-run

It will do everything except send anything, and write what it found to
`bot.log`. Read that log before letting it publish. The deal pages change
their layout from time to time, so the first real run is the one that proves
the reading is right.

## Normal use

    run-bot.cmd              both passes
    run-bot.cmd --check      only take down ended listings
    run-bot.cmd --collect    only find new deals

## On a schedule

Task Scheduler → Create Basic Task → Daily, repeat every 6 hours →
Start a program → point it at `run-bot.cmd` in this folder.

Leave "Run whether user is logged on or not" **off**. The bot opens a real
browser window on purpose, and it needs your desktop session to do that.

## What it changes on the site

Nothing directly. It sends what it finds to the pick inbox, and the site's
next refresh publishes the new picks and drops the ended ones. That matters:
**the bot never decides what is allowed on the site.** The existing filters
do that when a pick is published, so there is one copy of the policy rules
and the bot cannot get around them.

## Two rules built into it

- **It never invents a was-price.** A saving is shown only when the merchant's
  own page prints a struck-through original. No original on the page means no
  discount claimed.
- **It never removes what it could not read.** A timeout, a 5xx or an
  unreadable page counts as unknown, and unknown is left alone. A product
  wrongly taken down is worse than one dead card for another day.

## What to edit

`targets.json`. Add or remove deal pages, change the minimum discount, add
brands to the preferred list. No code changes needed.

## Files

| file | what it is |
|---|---|
| `ebf-bot.mjs` | the bot |
| `targets.json` | what it scans and how it ranks |
| `run-bot.cmd` | launcher, and first-run installer |
| `token.txt` | your pick token. **Never commit this.** |
| `bot.log` | what happened, every run |
| `browser-profile/` | the bot's own browser profile, so logins stick |

#!/usr/bin/env bash
# The ONE publish. Every store's refresh commits and pushes through this.
#
# Usage:  scripts/publish.sh "<commit message>" "<name>" "<email>"
#
# WHY THIS FILE EXISTS
# --------------------
# The same disease as the thirty-step rebuild. refresh-products and
# refresh-rakuten each carried a careful 40-line publish block -- rebase,
# retry five times, and if the conflict is only in generated files, yield to
# the run that already published a complete build. refresh-geekbuying
# carried three lines:
#
#     git commit -m "..."
#     git pull --rebase --autostash origin main
#     git push
#
# That was survivable while Geekbuying committed six files. The moment it
# started committing the whole site it conflicted on the first overlapping
# run and the refresh died:
#
#     error: could not apply 3bf9a63... Geekbuying: refresh from the coupon
#     sheet
#
# Three copies of this logic cannot be kept in step by hand either.
#
# WHY YIELDING IS CORRECT
# -----------------------
# Every path these jobs write is generated. A conflict in one is not a
# disagreement a person can settle: the other run pushed a COMPLETE build of
# the same catalogue, so its copy is already right and this run's is
# superseded.
#
# Resetting drops data/feed-stamps.json with it, which is the point -- the
# stamp must not claim work that was thrown away, so the next run re-imports
# and republishes. At worst this store's fresh prices wait one cycle.
# Before this existed, the rebase conflicted and the run exited 1, which is
# where a large share of the failure emails came from.
#
# A conflict anywhere else is a real problem and still fails loudly.
set -o pipefail

MESSAGE="${1:?a commit message is required}"
WHO="${2:-EBF refresh}"
EMAIL="${3:-noreply@blackfridaydealseveryday.com}"

git config user.name  "$WHO"
git config user.email "$EMAIL"

# Stage everything the rebuild produced. This replaced a column of hand-kept
# "git add <path>" lines whose own comment admitted they could not keep up:
# on 21 Dec the CJ refresh failed because search.html had gained a
# cache-buster nobody had added a line for. They also never staged
# DELETIONS, so a rebuild that removed a deal page left the dead page
# committed.
#
# .gitignore already holds what must never be committed: .env, *.pat,
# secrets/, the CJ token and the private claude/ notes.
git add -A

if git diff --cached --quiet; then
  echo "nothing changed - no commit"
  [ -n "${GITHUB_OUTPUT:-}" ] && echo "published=no" >> "$GITHUB_OUTPUT"
  exit 0
fi

git commit -m "$MESSAGE"

# Everything the rebuild writes. Kept deliberately wide because `git add -A`
# stages more than the old per-path lists did: js/ carries catalog.js, and
# the cache-buster lands in search.html, index.html and categories.html.
#
# posts/ added 22 Dec. posts/today.txt is built by build-posts-feed.py and
# served at /posts/today.txt, but it was missing from this list, so a
# morning-briefing run that hit a rebase conflict would have been told it was
# carrying hand-written work and refused to publish. Found while tracing the
# shelf-check failures, before it had cost a run.
#
# A RUN LOG IS NOT A GENERATED FILE. Do not add one here to make a job pass:
# write it to $RUNNER_TEMP instead. gate.py check 25 enforces that.
# glitch/ was missing from this list until 24 Dec, and the omission failed a
# whole Rakuten refresh. glitch/index.html is written by build-glitch-shelf.py
# like any other shelf, but because the pattern did not say so, the guard below
# read it as hand-written source, refused to yield, and exited 1. The guard was
# right to refuse what it thought it saw; the list it checks against was wrong.
# Every other build-script output directory was already covered -- about,
# assets, black-friday, data, deal, deals, feeds, guides, posts, type -- and
# check-publish-generated.py now proves that stays true.
GENERATED='^(data/|deal/|deals/|api/|feeds/|js/|posts/|black-friday/|about/|guides/|type/|compare/|plans/|beauty/|glitch/|coupons/|assets/|sitemap[^/]*\.xml|categories\.html|index\.html|search\.html)'

# REBUILD AFTER A CLEAN REBASE, NOT ONLY AFTER A CONFLICT.
#
# 28 Dec, run 52390488580: "Pull request check" went red on main with
#
#     ! the rebuild changed files this branch has not committed:
#     !   type/index.html
#     !   type/software/index.html
#
# and MJ got the failure email he had asked twice not to get.
#
# Nothing conflicted. The rebase was clean. The commit carried generated
# pages built against the data as it stood BEFORE the rebase, and the rebase
# brought in a refresh that moved the catalogue -- "Software 42 tracked"
# became 41. CI rebuilt from the newer data, got 41, and correctly reported
# that the committed page said something else.
#
# This is the same disease scripts/rebuild-generated.sh was written for on
# 22 Dec ("every time the catalogue count moved -- which is most runs"),
# arriving by a route that file cannot cover: the data changes under the
# commit AFTER the gate has already run.
#
# So a clean rebase is not the end of the job. Whatever the rebase pulled in
# may have moved what the generated pages say, and they have to be rebuilt
# against it before the push.
rebuild_after_rebase() {
  echo "rebase pulled in new commits - rebuilding generated pages against them"
  if ! scripts/rebuild-generated.sh; then
    echo "::error::the rebuild failed after rebasing; not pushing a commit"
    echo "::error::whose generated pages do not match the data on main."
    return 1
  fi
  if git diff --quiet && git diff --cached --quiet; then
    echo "  the rebase did not move anything the builders write"
    return 0
  fi
  echo "  generated pages moved with the new data; folding them in"
  git add -A
  git commit --amend --no-edit --quiet
  return 0
}

pushed=no
for attempt in 1 2 3 4 5; do
  if git push; then pushed=yes; break; fi
  echo "push rejected (attempt $attempt) - rebasing onto the new main"
  before=$(git rev-parse origin/main 2>/dev/null || echo none)
  if ! git pull --rebase --autostash origin main; then
    conflicts=$(git diff --name-only --diff-filter=U)
    echo "conflicted files:"; echo "$conflicts"
    outside=$(echo "$conflicts" | grep -vE "$GENERATED" || true)
    git rebase --abort || true
    if [ -n "$outside" ]; then
      echo "::error::conflict outside the generated files, so this needs a person:"
      echo "$outside"
      exit 1
    fi
    # YIELDING IS ONLY EVER SAFE FOR GENERATED FILES.
    #
    # 22 Dec: a Geekbuying refresh published while job 4 was being pushed.
    # The conflict was confined to generated paths, so this yielded as
    # designed -- and `git reset --hard` took the whole commit with it,
    # including three brand-new source files (js/deal-score.js,
    # scripts/deal_score.py and its test). They were recoverable from the
    # reflog, but only because someone went looking; a scheduled run would
    # have discarded them silently and reported success.
    #
    # The reasoning behind yielding holds for a rebuild: the other run
    # pushed a complete build of the same catalogue, so its copy is already
    # right and this one is superseded. It does not hold for a file that
    # exists nowhere else. So before resetting, check whether this commit
    # carries anything outside the generated set, and refuse to throw that
    # away -- a refresh never writes source, so this costs the store
    # workflows nothing and only ever fires for hand-written work.
    git fetch origin main
    carried=$(git diff --name-only origin/main...HEAD | grep -vE "$GENERATED" || true)
    if [ -n "$carried" ]; then
      echo "::error::this commit carries files a refresh never writes, so yielding would destroy them:"
      echo "$carried" | sed 's/^/    /'
      echo "Not resetting. Rebase onto origin/main by hand and push again:"
      echo "    git pull --rebase origin main && scripts/publish.sh \"<message>\""
      exit 1
    fi
    git reset --hard origin/main
    echo "::notice::another run published a complete build while this one was working, so this run yields to it. The feed stamps reset with it, so the next run re-imports and republishes."
    [ -n "${GITHUB_OUTPUT:-}" ] && echo "published=no" >> "$GITHUB_OUTPUT"
    exit 0
  fi
  # The rebase was CLEAN. That is not the same as nothing having changed:
  # whatever it pulled in may have moved what the generated pages say, and
  # the gate on main will rebuild and check them. See rebuild_after_rebase.
  after=$(git rev-parse origin/main 2>/dev/null || echo none)
  if [ "$before" != "$after" ]; then
    rebuild_after_rebase || exit 1
  fi
  sleep $(( attempt * 5 ))
done

if [ "$pushed" != yes ]; then
  echo "::error::could not publish the refresh after 5 attempts"
  exit 1
fi

echo "published=yes"
[ -n "${GITHUB_OUTPUT:-}" ] && echo "published=yes" >> "$GITHUB_OUTPUT"
exit 0

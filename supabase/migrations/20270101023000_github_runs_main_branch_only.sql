-- 1 Jan 2027: the health check counted a failed run on a draft PR branch as
-- the site failing. ops.github_runs now records head_branch (filled by
-- ops.github_watch_tick from GitHub's runs list) and ops.health_snapshot
-- judges scheduled jobs on main only. Applied live as migration
-- github_runs_main_branch_only, which edits both functions in place:
alter table ops.github_runs add column if not exists head_branch text;
-- github_watch_tick: insert/upsert now carries x->>'head_branch'.
-- health_snapshot section 7: "and coalesce(head_branch, 'main') = 'main'".

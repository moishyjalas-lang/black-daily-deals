-- 31 Dec 2026: alerts-sweep downloaded all ~16,000 live deals every 15
-- minutes (~1.5M rows a day) to match 5 watchers, which pushed the org over
-- its egress quota. This returns only deals containing at least one watcher
-- word, using the same word rule as the sweep. The sweep still applies all its
-- own rules on top, so results are identical (verified by dry run).
create or replace function public.watcher_deal_candidates(p_patterns text[])
returns setof public.deals_live
language sql stable
set search_path = public
as $$
  select d.* from public.deals_live d
  where cardinality(p_patterns) > 0
    and (d.title || ' ' || coalesce(d.subcategory,'') || ' ' || coalesce(d.product_type,'')
         || ' ' || coalesce(array_to_string(d.tags,' '),'')) ~* any (p_patterns)
$$;
revoke all on function public.watcher_deal_candidates(text[]) from public, anon, authenticated;
grant execute on function public.watcher_deal_candidates(text[]) to service_role;

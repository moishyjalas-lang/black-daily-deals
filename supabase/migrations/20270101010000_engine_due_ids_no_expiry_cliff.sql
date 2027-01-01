-- 1 Jan 2027: non-deal Amazon products became due at 22h and expire at 23h
-- (a one-hour window, 15% of each run), so after the 34k top-up ~1,450 sat
-- expired while every deal was fresh. Now due from 18h; past 21h is urgent
-- and goes ahead of deal refreshes, up to 60% of a run.
CREATE OR REPLACE FUNCTION public.engine_due_ids(p_store text, p_limit integer, p_front_share numeric DEFAULT 0.25)
 RETURNS TABLE(external_id text, tier integer)
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'public', 'pg_catalog'
AS $function$
with front_ids as (
  select s.external_id
    from public.homepage_slate s
    join public.homepage_groups g on g.label = s.grp and g.active
   where s.day = public.et_today() and s.store = p_store and s.rank <= g.per_day + 1
  union
  select d.external_id from public.deals_live d where d.store = p_store and d.glitch
),
t1 as (
  select p.external_id, 1 as tier, 1 as prio, p.fetched_at
    from public.live_prices p
    join front_ids f on f.external_id = p.external_id
   where p.store = p_store
     and (p.fetched_at is null or p.fetched_at < now() - interval '10 minutes')
   order by p.fetched_at nulls first
   limit greatest(1, floor(p_limit * p_front_share))::int
),
t3_all as (
  select p.external_id, 3 as tier, p.fetched_at,
         (p.status = 'pending' or p.fetched_at is null or p.fetched_at < now() - interval '21 hours') as urgent,
         row_number() over (order by (p.status = 'pending') desc, p.fetched_at nulls first) rn
    from public.live_prices p
   where p.store = p_store
     and not (p.status = 'ok' and coalesce(p.in_stock, false) and coalesce(p.discount, 0) >= 15)
     and (p.status = 'pending' or p.fetched_at is null or p.fetched_at < now() - interval '18 hours')
     and not exists (select 1 from t1 where t1.external_id = p.external_id)
),
t2 as (
  select p.external_id, 2 as tier, 3 as prio, p.fetched_at
    from public.live_prices p
   where p.store = p_store
     and p.status = 'ok' and coalesce(p.in_stock, false) and coalesce(p.discount, 0) >= 15
     and p.fetched_at < now() - interval '5 hours'
     and not exists (select 1 from t1 where t1.external_id = p.external_id)
   order by p.fetched_at
   limit p_limit
)
select external_id, tier from (
  select external_id, tier, prio, fetched_at from t1
  union all
  select external_id, tier,
         case when (urgent and rn <= greatest(1, floor(p_limit * 0.60)))
                or rn <= greatest(1, floor(p_limit * 0.15)) then 2 else 4 end,
         fetched_at
    from t3_all where rn <= p_limit
  union all
  select external_id, tier, prio, fetched_at from t2
) x
order by prio, fetched_at nulls first
limit p_limit;
$function$;

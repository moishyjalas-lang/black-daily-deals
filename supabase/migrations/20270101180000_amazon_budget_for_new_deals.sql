-- 1 Jan 2027. MJ: "I want to have a lot of new deals ... It still has to add
-- more and more and more."
--
-- What was happening: the jobs' 3,000 daily Amazon calls were first come,
-- first served. On 31 Dec the shelf check (a count of how full shelves are;
-- it finds nothing) took 2,505 of them, so the top-up -- the job that asks
-- Amazon for products at 15%+ off -- got 0 calls on 31 Dec and 1 Jan, and
-- discovery got 120. 127 new Amazon products in a day.
--
-- At the same time the price engine spent ~6,600 calls a day re-checking
-- deals we already show every 5 hours. Amazon's rule is 24 hours; the
-- homepage items stay on their 10-minute check.
--
-- Changes:
-- 1. Each job gets its own daily ceiling inside the jobs' share, so no job can
--    starve the ones that find new deals.
-- 2. The jobs' share rises from 3,000 to 5,000 a day. Total stays 15,000;
--    the engine keeps 10,000 guaranteed, above the ~8,500 it needs after (3).
-- 3. Showable deals are re-checked every 8 hours instead of 5 (still well
--    inside Amazon's 24 hours; anything with an Amazon end time is already
--    taken down when that time passes, by deals_live).

alter table ops.amazon_budget add column if not exists source_max jsonb not null default '{}'::jsonb;

update ops.amazon_budget
   set jobs_max = 5000,
       source_max = '{"amazon-topup": 2600, "discover": 1200, "partner-prices": 400, "shelf-check": 500}'::jsonb,
       note = '1 Jan: jobs share 5,000 with a ceiling per job (top-up 2,600, discover 1,200, partner-prices 400, shelf-check 500) so the deal finders are never starved. Engine keeps 10,000 guaranteed; deals re-checked every 8h (was 5h).'
 where singleton;

create or replace function ops.amazon_take(p_source text, p_want integer)
 returns integer
 language plpgsql
 security definer
 set search_path to 'ops', 'pg_catalog'
as $function$
declare b ops.amazon_budget; used_all int; used_jobs int; used_src int; room int; granted int;
  src_max int;
  h timestamptz := date_trunc('hour', now());
begin
  if p_source is null or p_source !~ '^[a-z0-9][a-z0-9-]{1,40}$' then
    raise exception 'bad source';
  end if;
  if p_want is null or p_want < 1 then return 0; end if;
  -- one taker at a time, so two jobs cannot both spend the last calls
  select * into b from ops.amazon_budget where singleton for update;
  select coalesce(sum(calls), 0),
         coalesce(sum(calls) filter (where source <> 'price-engine'), 0),
         coalesce(sum(calls) filter (where source = p_source), 0)
    into used_all, used_jobs, used_src
    from ops.amazon_calls where hour > now() - interval '24 hours';
  room := b.daily_cap - used_all;
  if p_source <> 'price-engine' then
    room := least(room, b.jobs_max - used_jobs);
    -- a job's own ceiling, when it has one
    src_max := (b.source_max ->> p_source)::int;
    if src_max is not null then room := least(room, src_max - used_src); end if;
  end if;
  granted := greatest(0, least(p_want, room, 500));
  insert into ops.amazon_calls (hour, source, calls, refused)
  values (h, p_source, granted, case when granted < p_want then p_want - granted else 0 end)
  on conflict (hour, source) do update
    set calls = ops.amazon_calls.calls + excluded.calls,
        refused = ops.amazon_calls.refused + excluded.refused;
  return granted;
end $function$;

-- 3. engine_due_ids: tier 2 (showable deals) due after 8 hours, was 5.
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
     and p.fetched_at < now() - interval '8 hours'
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

-- 4. Discovery and the top-up are fired by Supabase Cron, not GitHub's
--    scheduler, which ran discovery 2-3 times a day instead of 8.
select cron.schedule('ebf-discover', '23 */3 * * *', $$select ops.fire_workflow('discover.yml')$$);
select cron.schedule('ebf-amazon-topup', '43 7,15,23 * * *', $$select ops.fire_workflow('amazon-topup.yml')$$);

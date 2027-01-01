-- 1 Jan 2027. MJ: "I want to have all the good deals from Amazon every single
-- day ... the new ones are coming as well, the old ones don't have to leave."
--
-- Two changes to how the price engine spends Amazon's daily allowance. Deals
-- are not touched: every product on sale keeps its place and its checks.
--
-- 1. SLEEP LANE. A product that has not been 15%+ off for 3 days is checked
--    every 3 days instead of every 18-21 hours. It is never dropped: the
--    ASIN stays on our list (our own decision, not Amazon content), and the
--    moment a check finds it on sale again it is awake and on the site.
--    Amazon content may only be held 24 hours (IP License 2(h)), so when a
--    sleeping product's price expires, its title, image and price are
--    cleared and it is marked 'asleep' until its next check.
--    The clock starts today for everything, so nothing sleeps before 4 Jan.
--
-- 2. SEEN FIRST. Pages report which Amazon cards a shopper actually had on
--    screen (js/keep-fresh.js -> ebf_seen). Any of those last checked over an
--    hour ago goes to the front of the engine's queue, up to 15% of a run.
--    The cards people are looking at are the freshest ones.

alter table public.live_prices add column if not exists last_deal_at timestamptz;
update public.live_prices set last_deal_at = now() where store = 'Amazon' and last_deal_at is null;

create or replace function public.live_prices_mark_deal()
 returns trigger
 language plpgsql
 set search_path to 'public', 'pg_catalog'
as $function$
begin
  if new.status = 'ok' and coalesce(new.in_stock, false) and coalesce(new.discount, 0) >= 15 then
    new.last_deal_at := now();
  elsif tg_op = 'INSERT' and new.last_deal_at is null then
    new.last_deal_at := now();      -- a new product gets its 3 days to show a deal
  end if;
  return new;
end $function$;

drop trigger if exists live_prices_mark_deal on public.live_prices;
create trigger live_prices_mark_deal
  before insert or update on public.live_prices
  for each row when (new.store = 'Amazon')
  execute function public.live_prices_mark_deal();

-- What shoppers had on screen, for the engine. ASINs only, nothing personal.
create table if not exists ops.seen_recent (
  external_id text primary key,
  seen_at timestamptz not null default now()
);

create or replace function public.ebf_seen(p_ids text[])
 returns integer
 language plpgsql
 security definer
 set search_path to 'public', 'ops', 'pg_catalog'
as $function$
declare n int;
begin
  if p_ids is null then return 0; end if;
  insert into ops.seen_recent as s (external_id, seen_at)
  select distinct x, now()
    from unnest(p_ids[1:200]) x
   where x ~ '^[A-Z0-9]{10}$'
     and exists (select 1 from public.live_prices p where p.store = 'Amazon' and p.external_id = x)
  on conflict (external_id) do update set seen_at = now()
   where s.seen_at < now() - interval '30 minutes';
  get diagnostics n = row_count;
  return n;
end $function$;

revoke all on function public.ebf_seen(text[]) from public;
grant execute on function public.ebf_seen(text[]) to anon, authenticated;

-- Clears Amazon content the moment it passes its 24-hour limit (only sleeping
-- products get that old; everything awake is rechecked first). Hourly.
create or replace function ops.amazon_expire_content()
 returns integer
 language plpgsql
 security definer
 set search_path to 'public', 'ops', 'pg_catalog'
as $function$
declare n int;
begin
  update public.live_prices
     set title = null, image_url = null, price = null, original_price = null,
         discount = null, availability = null, in_stock = null,
         deal_badge = null, deal_ends = null, deal_access = null,
         saving_basis_type = null, status = 'asleep'
   where store = 'Amazon' and expires_at < now() and status <> 'asleep';
  get diagnostics n = row_count;
  delete from ops.seen_recent where seen_at < now() - interval '1 day';
  return n;
end $function$;

select cron.schedule('ebf-amazon-expire', '41 * * * *', $$select ops.amazon_expire_content()$$);

-- A sleeping product is not dead. amazon_dead_sweep (which starts the clock
-- that retire-dead-amazon.py uses to drop products) leaves asleep rows alone:
-- they neither start, advance nor reset a dead clock.
create or replace function public.amazon_dead_sweep()
 returns table(recovered integer, newly_dead integer, still_dead integer)
 language plpgsql
 security definer
 set search_path to 'public'
as $function$
declare
  v_recovered integer;
  v_new integer;
  v_still integer;
begin
  with back as (
    delete from amazon_dead d
    using live_prices p
    where p.store = 'Amazon'
      and p.external_id = d.external_id
      and p.in_stock is true
      and p.status = 'ok'
    returning d.external_id
  )
  select count(*) into v_recovered from back;

  with dead as (
    insert into amazon_dead (external_id, first_dead_at, last_dead_at, last_status)
    select p.external_id, now(), now(), p.status
      from live_prices p
     where p.store = 'Amazon'
       and p.status <> 'asleep'
       and (p.in_stock is not true or p.status <> 'ok')
    on conflict (external_id) do nothing
    returning external_id
  )
  select count(*) into v_new from dead;

  with touched as (
    update amazon_dead d
       set last_dead_at = now(),
           last_status  = p.status,
           times_seen   = d.times_seen + 1
      from live_prices p
     where p.store = 'Amazon'
       and p.external_id = d.external_id
       and p.status <> 'asleep'
       and (p.in_stock is not true or p.status <> 'ok')
    returning d.external_id
  )
  select count(*) into v_still from touched;

  return query select v_recovered, v_new, v_still;
end;
$function$;

-- The engine's queue. Changes from 20270101180000: a 'seen' tier (cards a
-- shopper had on screen, over an hour old) rides with the front page, and
-- non-deals that have not been on sale for 3 days are due every 72 hours.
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
seen as (
  select p.external_id, 1 as tier, 1 as prio, p.fetched_at
    from ops.seen_recent s
    join public.live_prices p on p.store = p_store and p.external_id = s.external_id
   where s.seen_at > now() - interval '1 hour'
     and p.fetched_at < now() - interval '1 hour'
     and not exists (select 1 from t1 where t1.external_id = p.external_id)
   order by p.fetched_at
   limit greatest(1, floor(p_limit * 0.15))::int
),
t3_all as (
  select p.external_id, 3 as tier, p.fetched_at,
         (p.status = 'pending' or p.fetched_at is null
          or (p.fetched_at < now() - interval '21 hours'
              and coalesce(p.last_deal_at, now()) >= now() - interval '3 days')) as urgent,
         row_number() over (order by (p.status = 'pending') desc, p.fetched_at nulls first) rn
    from public.live_prices p
   where p.store = p_store
     and not (p.status = 'ok' and coalesce(p.in_stock, false) and coalesce(p.discount, 0) >= 15)
     and (p.status = 'pending' or p.fetched_at is null
          or (coalesce(p.last_deal_at, now()) >= now() - interval '3 days'
              and p.fetched_at < now() - interval '18 hours')
          or (p.last_deal_at < now() - interval '3 days'
              and p.fetched_at < now() - interval '72 hours'))
     and not exists (select 1 from t1 where t1.external_id = p.external_id)
     and not exists (select 1 from seen where seen.external_id = p.external_id)
),
t2 as (
  select p.external_id, 2 as tier, 3 as prio, p.fetched_at
    from public.live_prices p
   where p.store = p_store
     and p.status = 'ok' and coalesce(p.in_stock, false) and coalesce(p.discount, 0) >= 15
     and p.fetched_at < now() - interval '8 hours'
     and not exists (select 1 from t1 where t1.external_id = p.external_id)
     and not exists (select 1 from seen where seen.external_id = p.external_id)
   order by p.fetched_at
   limit p_limit
)
select external_id, tier from (
  select external_id, tier, prio, fetched_at from t1
  union all
  select external_id, tier, prio, fetched_at from seen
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

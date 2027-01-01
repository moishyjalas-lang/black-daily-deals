-- 1 Jan 2027, Price health run 53179744900 failed: "Could not reach the price
-- endpoint" -- HTTP 500. The site was fine. The check asked the API for an
-- exact count of every priced row (count=exact over ~46,000 rows), under the
-- public role's 3-second limit, at a moment the database was slow. Three jobs
-- counted whole tables this way on every run (check-stale-prices.py,
-- status-report.py, alerts-sweep); all three have failed on it today.
--
-- The counts are now taken once every 5 minutes by the database itself, where
-- no 3-second limit applies, and read back as one small row. A count that has
-- stopped refreshing says so by its own timestamp.

create table if not exists ops.site_counts (
  singleton boolean primary key default true check (singleton),
  priced_total integer not null,
  priced_amazon integer not null,
  deals_live integer not null,
  deals_live_amazon integer not null,
  counted_at timestamptz not null
);

create or replace function ops.refresh_site_counts()
 returns void
 language plpgsql
 security definer
 set search_path to 'public', 'ops', 'pg_catalog'
as $function$
declare a int; b int; c int; d int;
begin
  select count(*), count(*) filter (where store = 'Amazon') into a, b from public.live_prices_fresh;
  select count(*), count(*) filter (where store = 'Amazon') into c, d from public.deals_live;
  insert into ops.site_counts (singleton, priced_total, priced_amazon, deals_live, deals_live_amazon, counted_at)
  values (true, a, b, c, d, now())
  on conflict (singleton) do update set priced_total = excluded.priced_total,
    priced_amazon = excluded.priced_amazon, deals_live = excluded.deals_live,
    deals_live_amazon = excluded.deals_live_amazon, counted_at = excluded.counted_at;
end $function$;

create or replace function public.site_counts()
 returns jsonb
 language sql
 stable
 security definer
 set search_path to 'ops', 'pg_catalog'
as $function$
  select jsonb_build_object('priced_total', priced_total, 'priced_amazon', priced_amazon,
           'deals_live', deals_live, 'deals_live_amazon', deals_live_amazon,
           'counted_at', counted_at,
           'age_minutes', round(extract(epoch from now() - counted_at) / 60)::int)
    from ops.site_counts where singleton;
$function$;

revoke all on function public.site_counts() from public;
grant execute on function public.site_counts() to anon, authenticated, service_role;

select ops.refresh_site_counts();
select cron.schedule('ebf-site-counts', '*/5 * * * *', $$select ops.refresh_site_counts()$$);

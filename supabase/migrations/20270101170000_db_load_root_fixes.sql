-- 1 Jan 2027. Four GitHub jobs failed on the same day with 500/502/503 from
-- this database. Each failing request was a normally fast query (13-80 ms)
-- that hit the 3-second anon/authenticator limit. Cause: steady write and CPU
-- load from work that redid everything on every tick even when almost
-- nothing had changed.
--
-- 1. ops.record_feed_prices (every 15 min) joined all ~12,000 feed prices and
--    ran a 30-day-low subquery for every one of them, to change ~150 rows.
--    Now it only looks at products whose price row is missing or differs,
--    plus, once a day, rows whose 30-day low sits below today's price (that
--    low can age out without the price changing).
-- 2. ops.catalog_sync_tick (every 30 min) re-parsed the full 34k-ASIN and
--    feed catalogues even when the published files had not changed. It now
--    keeps an md5 of each file and skips the work when it is identical, still
--    stamping applied_at so the health check sees a live sync.
-- 3. live_prices had no index for "store = X order by fetched_at", which the
--    refresh readers run thousands of times a day (555 ms each, seq scan).

create index if not exists live_prices_store_fetched
  on public.live_prices (store, fetched_at);

alter table ops.catalog_sync_state add column if not exists content_md5 text;

create or replace function ops.record_feed_prices()
 returns jsonb
 language plpgsql
 security definer
 set search_path to 'public', 'pg_catalog'
as $function$
declare v_hist int; v_upd int;
begin
  create temp table _cur on commit drop as
  select * from (
    select distinct on (l.external_id) l.external_id as key, l.title, l.store, c.category, l.image_url as image,
           l.affiliate_url as url, round(l.price, 2) as price,
           round(l.original_price, 2) as op,
           case when l.discount is not null then round(l.discount)::int
                when l.original_price > l.price and l.original_price > 0
                  then round((l.original_price - l.price) / l.original_price * 100)::int
           end as discount,
           l.fetched_at,
           p.price as prior_price, p.prev_price as prior_prev, p.changed_at as prior_changed,
           p.product_key is null as is_new,
           (p.title, p.store, p.category, p.image, p.url, p.original_price, p.updated_at)
             is distinct from (l.title, l.store, c.category, l.image_url, l.affiliate_url,
                               round(l.original_price, 2), l.fetched_at) as meta_changed,
           p.discount as prior_discount, p.low_30d as prior_low
    from live_prices l
    join catalog_items c on c.store = l.store and c.external_id = l.external_id
    left join product_prices p on p.product_key = l.external_id
    where l.store <> 'Amazon' and l.price > 0 and l.affiliate_url is not null
    order by l.external_id, l.price, l.fetched_at desc
  ) x
  where is_new
     or prior_price is distinct from price
     or prior_discount is distinct from discount
     or meta_changed
     -- once a day (the 04:10 UTC run) recheck rows whose 30-day low is below
     -- today's price, since that low can age out without the price changing
     or (extract(hour from now() at time zone 'UTC') = 4
         and extract(minute from now()) < 15 and prior_low < price);

  insert into price_history (product_key, price, seen_at)
  select key, price, fetched_at from _cur
  where prior_price is distinct from price;
  get diagnostics v_hist = row_count;

  insert into product_prices as pp
    (product_key, title, store, category, image, url, price, prev_price, low_30d,
     original_price, discount, updated_at, changed_at)
  select c.key, c.title, c.store, c.category, c.image, c.url, c.price,
         case when c.prior_price is distinct from c.price then c.prior_price else c.prior_prev end,
         least(c.price, (select min(h.price) from price_history h
                         where h.product_key = c.key and h.seen_at > now() - interval '30 days')),
         c.op, c.discount, c.fetched_at,
         case when c.prior_price is distinct from c.price then now() else c.prior_changed end
  from _cur c
  on conflict (product_key) do update set
    title = excluded.title, store = excluded.store, category = excluded.category,
    image = excluded.image, url = excluded.url, price = excluded.price,
    prev_price = excluded.prev_price, low_30d = excluded.low_30d,
    original_price = excluded.original_price, discount = excluded.discount,
    updated_at = excluded.updated_at, changed_at = excluded.changed_at
  where (pp.title, pp.store, pp.category, pp.image, pp.url, pp.price, pp.prev_price,
         pp.low_30d, pp.original_price, pp.discount, pp.updated_at, pp.changed_at)
        is distinct from
        (excluded.title, excluded.store, excluded.category, excluded.image, excluded.url,
         excluded.price, excluded.prev_price, excluded.low_30d, excluded.original_price,
         excluded.discount, excluded.updated_at, excluded.changed_at);
  get diagnostics v_upd = row_count;

  return jsonb_build_object('candidates', (select count(*) from _cur),
                            'price_changes', v_hist, 'rows_written', v_upd);
end $function$;

create or replace function ops.catalog_sync_tick()
 returns jsonb
 language plpgsql
 security definer
 set search_path to 'public', 'extensions', 'net', 'pg_catalog'
as $function$
declare
  s record;
  r record;
  n integer;
  h text;
  out jsonb := '{}'::jsonb;
begin
  for s in select * from ops.catalog_sync_state loop
    if s.request_id is null then continue; end if;
    select * into r from net._http_response where id = s.request_id;
    if r is null then
      out := out || jsonb_build_object(s.name, 'response not back yet');
      continue;
    end if;
    if r.status_code <> 200 or r.content is null or length(r.content) < 1000 then
      update ops.catalog_sync_state
         set note = 'skipped: status ' || coalesce(r.status_code::text,'?') ||
                    ', ' || coalesce(length(r.content),0) || ' bytes -- kept last good data',
             request_id = null
       where name = s.name;
      out := out || jsonb_build_object(s.name, 'bad response, kept last good data');
      continue;
    end if;

    -- The published file is byte-identical to the one already applied:
    -- nothing to parse or write. Still a successful sync.
    h := md5(r.content);
    if h = s.content_md5 then
      update ops.catalog_sync_state
         set applied_at = now(), applied_rows = 0, note = 'unchanged file, nothing to apply',
             request_id = null
       where name = s.name;
      out := out || jsonb_build_object(s.name, 'unchanged');
      continue;
    end if;

    if s.name = 'amazon_asins' then
      insert into public.catalog_items (store, external_id, category, subcategory, source)
      select distinct on (a->>'asin') 'Amazon', a->>'asin', a->>'category', a->>'subcategory', 'discovery'
        from jsonb_array_elements(r.content::jsonb -> 'asins') a
       where a->>'asin' is not null
      on conflict (store, external_id) do update
        set category = excluded.category, subcategory = excluded.subcategory, last_seen = now()
        where catalog_items.source is distinct from 'owner'
          and (catalog_items.category, catalog_items.subcategory)
              is distinct from (excluded.category, excluded.subcategory);
      get diagnostics n = row_count;

      insert into public.live_prices (store, external_id, expires_at, status)
      select 'Amazon', c.external_id, now() - interval '1 minute', 'pending'
        from public.catalog_items c
       where c.store = 'Amazon'
         and not exists (select 1 from public.live_prices p
                          where p.store = 'Amazon' and p.external_id = c.external_id)
      on conflict do nothing;

    elsif s.name = 'feed_catalog' then
      with rows as (
        select distinct on (coalesce(p->>'store','?'), p->>'id')
               coalesce(p->>'store','?') store, p->>'id' id, p->>'title' title,
               p->>'image' image, p->>'affiliate_url' url,
               case when p->>'price' ~ '^\s*[0-9]+(\.[0-9]+)?\s*$' then (p->>'price')::numeric end price,
               case when p->>'original_price' ~ '^\s*[0-9]+(\.[0-9]+)?\s*$' then (p->>'original_price')::numeric end was,
               case when p->>'discount' ~ '^\s*-?[0-9]+(\.[0-9]+)?\s*$' then round((p->>'discount')::numeric)::int end disc,
               p->>'category' cat, p->>'subcategory' sub, p->>'type' ptype, case when p->>'last_verified' ~ '^\d{4}-\d{2}-\d{2}' then least((p->>'last_verified')::timestamptz, now()) end lv
          from jsonb_array_elements(r.content::jsonb) p
         where p->>'id' is not null and p->>'title' is not null and p->>'affiliate_url' is not null
      ), items as (
        insert into public.catalog_items (store, external_id, category, subcategory, product_type, source)
        select store, id, cat, sub, ptype, 'feed' from rows
        on conflict (store, external_id) do update
          set category = excluded.category, subcategory = excluded.subcategory,
              last_seen = now()
          where (catalog_items.category, catalog_items.subcategory) is distinct from (excluded.category, excluded.subcategory)
        returning 1
      )
      insert into public.live_prices (store, external_id, title, image_url, affiliate_url, price,
             original_price, discount, currency, in_stock, status, fetched_at, expires_at)
      select store, id, title, image, url, price, was, disc, 'USD', true, 'ok', coalesce(lv, now()), coalesce(lv, now()) + interval '72 hours' from rows where price > 0
      on conflict (store, external_id) do update
        set title = excluded.title, image_url = excluded.image_url,
            affiliate_url = excluded.affiliate_url, price = excluded.price,
            original_price = excluded.original_price, discount = excluded.discount,
            in_stock = true, status = 'ok', fetched_at = excluded.fetched_at, expires_at = excluded.expires_at
        where (live_prices.title, live_prices.image_url, live_prices.affiliate_url,
               live_prices.price, live_prices.original_price, live_prices.discount, live_prices.status)
              is distinct from (excluded.title, excluded.image_url, excluded.affiliate_url,
               excluded.price, excluded.original_price, excluded.discount, 'ok')
           or live_prices.fetched_at is distinct from excluded.fetched_at;
      get diagnostics n = row_count;
    end if;

    update ops.catalog_sync_state
       set applied_at = now(), applied_rows = n, note = 'applied (changed rows only)',
           request_id = null, content_md5 = h
     where name = s.name;
    out := out || jsonb_build_object(s.name, n);
  end loop;

  update ops.catalog_sync_state
     set request_id = net.http_get(
           case name
             when 'amazon_asins' then 'https://blackfridaydealseveryday.com/data/amazon-asins.json?s='
             else 'https://blackfridaydealseveryday.com/data/catalog.json?s=' end
           || extract(epoch from now())::bigint,
           timeout_milliseconds := 60000),
         requested_at = now()
   where request_id is null;

  return out;
end;
$function$;

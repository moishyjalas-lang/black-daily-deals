-- 31 Dec 2026 (Supabase egress). Two jobs downloaded whole tables only to
-- count rows; the database now sums them, one row per group.
create or replace view public.product_prices_store_freshness
with (security_invoker = on) as
  select store, count(*)::int as rows, max(updated_at) as newest
  from public.product_prices
  where coalesce(trim(store), '') <> ''
  group by store;
grant select on public.product_prices_store_freshness to anon, authenticated, service_role;

create or replace view public.catalog_amazon_type_counts
with (security_invoker = on) as
  select product_type, count(*)::int as products
  from public.catalog_items
  where store = 'Amazon' and product_type is not null
  group by product_type;
grant select on public.catalog_amazon_type_counts to anon, authenticated, service_role;

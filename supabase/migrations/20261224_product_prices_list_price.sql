-- The list price, so a network product can be ranked at all.
--
-- all_products showed the hole at once: of 25,152 network rows, only FOUR
-- had prev_price above price. prev_price is the previously SEEN price --
-- price tracking, not a discount -- so on a stable row it equals price and
-- no discount can come from it. Amazon rows carry a real `discount`;
-- network rows carried none, so any "best 100" would have been Amazon-only,
-- which is the complaint this work started from.
--
-- The data was never missing: data/products.json carries original_price and
-- discount straight from the feed. The upsert in alerts-sweep simply never
-- wrote them. 762 rows were backfilled from data/catalog.json on 24 Dec.
alter table public.product_prices
  add column if not exists original_price numeric(10,2),
  add column if not exists discount       integer;

comment on column public.product_prices.original_price is
  'List/was price as the network feed gives it. NOT prev_price, which is '
  'the previously observed price and equals price on a stable row.';
comment on column public.product_prices.discount is
  'Percent off, from the feed. Written by alerts-sweep alongside price.';

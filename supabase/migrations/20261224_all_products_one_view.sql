-- ONE list of everything we sell, whoever sells it.
--
-- 23 Dec, MJ: "why don't I see other items anymore, only Amazon?",
-- "all stores feed ONE database and land in the right categories",
-- "every subcategory holds the 100 BEST deals in it".
--
-- None was possible: there was no single list to rank. Amazon lived in
-- live_prices (20,295 rows, read by 7 build scripts) and every other store
-- in product_prices (25,152 rows across 27 stores, read by NONE). A shopper
-- searching "trash bags" found nothing while 66 Amazon trash-bag deals sat
-- in the other table.
--
-- WHY A VIEW. Amazon's Associates agreement 2(h): titles, prices and images
-- may be cached 24 hours, ASINs indefinitely. A view copies nothing -- it
-- reads live_prices_fresh, which carries expires_at > now(), so an aged row
-- stops appearing. Copying these rows into a table, or into catalog.json in
-- the public repo, is the breach undone on 20 Dec. This must stay a view.
--
-- original_price is cast to plain numeric: the Amazon side is unqualified
-- numeric and product_prices.original_price is numeric(10,2), and a view
-- cannot have a column type changed in place.
drop view if exists public.all_products;

create view public.all_products as
select 'amazon'::text as source, l.external_id as id, l.title, l.store,
       null::text as category, l.image_url as image,
       coalesce(l.affiliate_url,
                'https://www.amazon.com/dp/' || l.external_id) as url,
       l.price::numeric, l.original_price::numeric, l.discount,
       null::numeric as low_30d, l.in_stock, now() as updated_at
from public.live_prices_fresh l
where l.price is not null and coalesce(l.in_stock, true)
union all
select 'network'::text, p.product_key, p.title, p.store, p.category,
       p.image, p.url, p.price::numeric, p.original_price::numeric,
       coalesce(p.discount,
         case when p.original_price is not null
               and p.original_price > p.price and p.original_price > 0
              then round(((p.original_price - p.price) / p.original_price) * 100)::int
         end),
       p.low_30d::numeric, true, p.updated_at
from public.product_prices p
where p.price is not null;

grant select on public.all_products to anon, authenticated;

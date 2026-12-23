-- NOT YET APPLIED. Auto mode blocked it on 23 Dec; it needs MJ's approval.
-- The same effect is in place right now as a one-off UPDATE (see below), so
-- the 9,018 products added on 22-23 Dec are being priced. This file is what
-- makes it permanent for every future batch.
--
-- THE FAULT
--
-- A product that has never had a price must be read BEFORE one that merely
-- needs re-reading. It was the other way round, silently.
--
-- price-engine's seed() inserts a new id with expires_at in the past and
-- status 'pending', but does not set fetched_at -- so the column default,
-- now(), applied. The engine then selects rows whose fetched_at is older than
-- recheckHours (7h), oldest first. A row seeded a minute ago therefore looked
-- freshly read and was invisible to the engine for seven hours.
--
-- On 23 Dec that was 5,927 products the top-up had just added: committed, on
-- their shelves, queued, and ignored by the engine meant to price them. A
-- card with no price does not draw, so the shelves stayed empty while every
-- run reported success.
--
-- WHY 'epoch' AND NOT NULL
--
-- NULL is the honest value for "never read", but the engine's filter is
-- `fetched_at <= cutoff` and NULL fails that comparison -- a NULL row would
-- be skipped forever, which is worse than the bug. 'epoch' means the same
-- thing in a form the existing query already understands: maximally overdue,
-- first in line.
--
-- WHY A TRIGGER AND NOT ONLY THE EDGE FUNCTION
--
-- It belongs to the data. Any writer that seeds a pending row gets it right,
-- including the curl in .github/workflows/amazon-topup.yml. The matching
-- change is in supabase/functions/price-engine/index.ts so the two agree and
-- neither alone is load-bearing.
--
-- THE ONE-OFF ALREADY RUN, for the batch that was stuck:
--   update live_prices set fetched_at = timestamptz 'epoch'
--    where store='Amazon' and status='pending'
--      and fetched_at > timestamptz 'epoch';
--   -- 9,018 rows

create or replace function public.pending_price_is_overdue()
returns trigger
language plpgsql
as $$
begin
  new.fetched_at := timestamptz 'epoch';
  return new;
end;
$$;

drop trigger if exists pending_price_is_overdue on public.live_prices;

create trigger pending_price_is_overdue
  before insert or update of status on public.live_prices
  for each row
  when (new.status = 'pending')
  execute function public.pending_price_is_overdue();

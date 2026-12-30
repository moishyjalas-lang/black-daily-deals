# 30 Dec 2026 — core system build: migrations applied

The exact SQL of each migration below is held by the database itself in
`supabase_migrations.schema_migrations` (query by `version`). Applied through
the Supabase migration tool, in this order.

| Version | Name | What it does |
| --- | --- | --- |
| 20261230043533 | profiles_record_provider_and_last_sign_in | Sign-in door and last sign-in on profiles, shown in Owner HQ |
| 20261230193636 | job_health_watch_alerts_and_missing_days | Watchdog checks alerts and missing digest days |
| 20261230201304 | job_health_shabbos_is_not_a_fault | Saturday with no daily digest is the Shabbos pause, not a fault |
| 20261230201341 | job_health_use_shabbos_aware_digest_check | Wires that into job_health() |
| 20261230203740 | core_one_product_table | catalog_items, deal_coupons, saving_basis_type, deals_live view |
| 20261230204043 | catalog_sync_backup_path | Database pulls the published catalogues itself at :07 and :37 |
| 20261230221111 | homepage_groups_table | Everyday essentials and high-demand kinds for the homepage |
| 20261230221134 | homepage_slate_and_live_view | Daily slate (midnight Eastern) and homepage_live view |
| 20261230221300 | homepage_by_shelf_and_strict_proof | Groups match shelf and words; >70% off needs Amazon's own reference price |
| 20261230221355 | deals_live_family_wider | One card per product family (sizes and colours collapse) |
| 20261230221420 | homepage_live_recreate | Recreated so it carries the current columns |
| 20261230223849 | live_prices_read_grant_for_views | Shopper read grant the live views need |
| 20261230224026 | engine_due_ids_tiers | Price engine checks front page first, showable, then the rest |
| 20261230224110 | engine_due_ids_tier3_floor | Guaranteed slice for products that have just become deals |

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
| 20261230 (eve) | catalog_sync_write_only_changes | Catalogue sync writes only rows that changed; feed expiry 72h |
| 20261230 (eve) | alert_email_runs | One row per alert-email run, sent or not |
| 20261230 (eve) | watcher_sends_expired_status | A claimed match whose deal ended is retired as 'expired', never emailed |
| 20261230 (eve) | feed_price_history_from_one_table | ops.record_feed_prices(): feed history from live_prices; real 30-day low; updated_at = when the feed saw the price |
| 20261230 (eve) | edge_calls_record_real_answers | ops.fire_edge / ops.collect_edge_calls: every scheduled call and its real reply; sweep every 15 min, email 5 min after |
| 20261230 (eve) | all_edge_jobs_record_answers | Price engine, watchdog and digests record their answers too |
| 20261230 (eve) | deals_live_set_based_coupon_join | Best coupon picked once per product, not per row |
| 20261230 (eve) | live_prices_stored_pct_and_proof | pct_off and proven are stored columns: one definition, real planner statistics (homepage 285ms -> 17ms) |
| 20261230 (eve) | health_snapshot_results_not_runs | ops.health_snapshot() every 15 min: rules, homepage, shelves, edge answers, stuck alerts, catalogue sync -- one row per problem |
| 20261230 (eve) | job_health_reads_result_findings | job_health() reads those findings; the literal-phrase watcher check is removed |

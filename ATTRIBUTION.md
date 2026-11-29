# AI Attribution

Notable AI assistance used in this project (CS 372 course rule). Every AI-generated file also carries an attribution comment at the top.

| Date | Tool | What it helped with | Files |
|---|---|---|---|
| 2026-11-28 | Claude (claude.ai) | Product blueprint, design mockup, repo scaffold | `APP_BLUEPRINT.md`, `design/mockup/`, `CLAUDE.md`, `README.md` |
| 2026-11-28 | Claude (claude.ai) | Supabase schema: tables, RLS policies, triggers/RPCs, storage buckets, advisor fixes; RLS access test (private-account follow flow, admin self-promotion and direct quest insert blocked) | `supabase/migrations/*` |
| 2026-11-28 | Claude Code (Opus 5.5) | Phase 1 data foundation: Durham place scrapers (OSM Overpass, City of Durham ArcGIS, Duke calendar) with taxonomy mapping and dedup; Claude-based quest drafter (Message Batches + structured outputs); Streamlit labeling tool + guidelines + Cohen's κ; safety-set generator/splitter; Yelp loader with k-core and chronological/cold-start splits; catalog SQL exporter; unit tests; `docs/DATASET.md` (mock seed people/quests were added, then removed at the owner's request: seed is catalog-only) | `ml/`, `supabase/seed/`, `supabase/config.toml`, `supabase/templates/`, `docs/DATASET.md`, `requirements.txt` |
| 2026-11-28 | Claude Code (Opus 5.5) | Found and fixed while running `supabase db reset` for the first time: the function-grants migration referenced a dashboard-only function (`rls_auto_enable`), and `enforce_photo_limit()` failed on every quest photo insert. Added `places.expires_at` for time-bound Duke events | `supabase/migrations/20261129000600_function_grants.sql`, `…000800_places_expires_at.sql`, `…000900_fix_photo_limit_trigger.sql` |
| 2026-11-29 | Claude Code (Opus 5.5) | Quest quality: `quality_score` (judge) + generated `quality_blend` weighted toward user ratings, exported from judged drafts, documented as a ranking prior; labeling queue sorted by hidden judge score; empty-list skips in the quest schema | `supabase/migrations/20261129001000_quest_quality.sql`, `ml/src/sidequest_ml/data/{export_seed,quest_schema}.py`, `ml/labeling/app.py`, `APP_BLUEPRINT.md` §12.2 |

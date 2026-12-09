# AI Attribution

Notable AI assistance used in this project (CS 372 course rule). Every AI-generated file also carries an attribution comment at the top.

| Date | Tool | What it helped with | Files |
|---|---|---|---|
| 2026-11-28 | Claude (claude.ai) | Product blueprint (an internal planning document: product spec, build order, experiment plan; not part of the submission), design mockup, repo scaffold | `APP_BLUEPRINT.md` and `CLAUDE.md` (internal notes, removed from the repo), `design/mockup/`, `README.md` |
| 2026-11-28 | Claude (claude.ai) | Supabase schema: tables, RLS policies, triggers/RPCs, storage buckets, advisor fixes; RLS access test (private-account follow flow, admin self-promotion and direct quest insert blocked) | `supabase/migrations/*` |
| 2026-11-28 | Claude Code (Opus 5.5) | Phase 1 data foundation: Durham place scrapers (OSM Overpass, City of Durham ArcGIS, Duke calendar) with taxonomy mapping and dedup; Claude-based quest drafter (Message Batches + structured outputs); Streamlit labeling tool + guidelines + Cohen's κ; safety-set generator/splitter; Yelp loader with k-core and chronological/cold-start splits; catalog SQL exporter; unit tests; `docs/DATASET.md` (mock seed people/quests were added, then removed at the owner's request: seed is catalog-only) | `ml/`, `supabase/seed/`, `supabase/config.toml`, `supabase/templates/`, `docs/DATASET.md`, `requirements.txt` |
| 2026-11-28 | Claude Code (Opus 5.5) | Found and fixed while running `supabase db reset` for the first time: the function-grants migration referenced a dashboard-only function (`rls_auto_enable`), and `enforce_photo_limit()` failed on every quest photo insert. Added `places.expires_at` for time-bound Duke events | `supabase/migrations/20261129000600_function_grants.sql`, `…000800_places_expires_at.sql`, `…000900_fix_photo_limit_trigger.sql` |
| 2026-11-29 | Claude Code (Opus 5.5) | Quest quality: `quality_score` (judge) + generated `quality_blend` weighted toward user ratings, exported from judged drafts, documented as a ranking prior; labeling queue sorted by hidden judge score; empty-list skips in the quest schema | `supabase/migrations/20261129001000_quest_quality.sql`, `ml/src/sidequest_ml/data/{export_seed,quest_schema}.py`, `ml/labeling/app.py` |
| 2026-11-29 | Claude Code (Opus 5.5) | Switched auth to email + password with no confirmation email (replacing the planned emailed sign-in code; minimum password length 8; local config, removed code-email templates); `SETUP.md` with local/hosted Supabase steps, including the one-time migration-history repair | `supabase/config.toml`, `SETUP.md`, internal blueprint |
| 2026-11-29 | Claude Code (Opus 5.5) | Public accounts with instant follow: migration dropping follow requests, new-follower notifications, public completed quests and stats; the design mockup's names and content treated as placeholders only (no fake users seeded) | `supabase/migrations/20261129001100_public_accounts.sql` |
| 2026-11-29 | Claude Code (Opus 5.5) | Phase 2 recommender: Yelp feature/split pipeline, frozen MiniLM text embeddings, baselines (random/popularity/content), custom two-tower PyTorch model with in-batch softmax + logQ and BPR, leave-one-out training features, shared ranking metrics, experiments E1–E3 (tuning grid, optimizer comparison, baselines, ablation) with results; LinUCB re-ranker with quality prior and diversity rules; offline replay; unit tests | `ml/src/sidequest_ml/recsys/`, `ml/tests/test_recsys.py`, `ml/tests/test_bandit.py`, `docs/results/` |
| 2026-11-29 | Claude Code (Opus 5.5) | Phase 5 app foundation: Expo SDK 58 + Expo Router + NativeWind v4 setup, design tokens, fonts, QuestTicket / TabBar / PhotoCarousel / Sheet transcribed from the mockup, `/dev/components` gallery; verified by iOS/web bundling and 390 px screenshots | `apps/mobile/` |
| 2026-11-29 | Claude Code (Opus 5.5) | E4 simulation: 200 personas (Yelp k-means clusters + hand-written archetypes), one-time Claude persona judgments via Batches with offline 20-session replays for popularity / two-tower / LinUCB, reward rule: completing = 1 + 0.1·(rating − 3), saving = 0.6, an ignored quest counts as 0 only from its 3rd showing; replay ablation isolating the learning rule | `ml/src/sidequest_ml/simulation/`, `ml/src/sidequest_ml/recsys/replay.py` |
| 2026-11-29 | Claude Code (Opus 5.5) | E4 follow-up iteration: crowd feature + crowd prior in LinUCB (18-d context, backward-compatible state loading), simulator variants and results, `docs/ITERATIONS.md` #1; simulator validity check for the D3 personas (stratified blind sample, labeling-tool queue, agreement report with κ / Spearman / rating MAE) | `ml/src/sidequest_ml/recsys/bandit.py`, `ml/src/sidequest_ml/simulation/simulate.py`, `ml/labeling/app.py`, `ml/tests/test_bandit.py`, `docs/ITERATIONS.md` |
| 2026-11-29 | Claude Code (Opus 5.5) | Safety layer 1 (rules: per-attack-type regexes, hard-negative-aware, structural checks) with tests; CSV template and validator for the owner's hand-written safety examples | `ml/src/sidequest_ml/safety/`, `ml/src/sidequest_ml/data/safety_set.py`, `data/labels/safety_handwritten_template.csv`, `ml/tests/test_safety_rules.py` |
| 2026-11-29 | Claude Code (Opus 5.5) | Safety candidates generated with Claude Haiku 5.5 (355, owner's model choice, to be hand-labeled); E5 retrieval: BM25, dense (3 embedders with their prefixes), RRF fusion, cross-encoder rerank, 150-query neighbor-place eval set with LLM relevance grading and metrics | `ml/src/sidequest_ml/data/safety_set.py`, `ml/src/sidequest_ml/retrieval/` |
| 2026-12-07 | Claude Code (Opus 5.5) | Ran E5: Haiku 5.5 relevance grades for 150 queries (owner approved, about $0.045), evaluation run, paired-bootstrap confidence intervals | `ml/src/sidequest_ml/retrieval/embedder_eval.py`, `data/labels/retrieval/`, `docs/results/e5_retrieval.json` |
| 2026-12-07 | Claude Code (Opus 5.5) | Phase 4 API: FastAPI service (feed ranking, events → LinUCB, explain, onboarding, safety check, internal enqueue, auth, rate limits, cache, metrics, logging), numpy serving towers + export script, quest category migration, unit + integration tests | `services/api/`, `ml/src/sidequest_ml/serving/`, `supabase/migrations/20261207000100_quest_category.sql`, `supabase/seed/20_quest_vectors.sql` |
| 2026-12-07 | Claude Code (Opus 5.5) | Publish endpoint: validation, safety outcomes, Haiku quality judge (owner's model choice), ONNX MiniLM embedder verified against catalog embeddings, transactional insert with spin-offs, photos, new places; tests | `services/api/app/routes/publish.py`, `services/api/app/judge.py`, `services/api/app/embedder.py` |
| 2026-12-07 | Claude Code (Opus 5.5) | CI workflow (ML, API, local-Supabase end-to-end, app typecheck); admin moderation endpoints (review queue, approve/remove quests) with tests; deployment debugging (Render runtime, database URL) | `.github/workflows/ci.yml`, `services/api/app/routes/admin.py` |
| 2026-12-07 | Claude Code (Opus 5.5) + Claude API | Safety set labels: Claude Sonnet 5.5 generated 300 subtle adversarial quests and labeled all 655 generated safety quests blind with the labeling rubric (owner approved, about $1.50); the author labeled 35 of them blind, including a 19-item spot check, to measure agreement (stated in `docs/DATASET.md`). Code: AI labeler (Batches), frozen splits, blind review queue, agreement report, DeBERTa-v3-small safety classifier with threshold tuning, Haiku 5.5 caution judge, E7 ablation | `ml/src/sidequest_ml/data/safety_set.py`, `ml/src/sidequest_ml/safety/{classifier,judge,e7}.py`, `ml/labeling/app.py`, `data/labels/ai/`, `docs/results/` |
| 2026-12-07 | Claude Code (Opus 5.5) + Claude API | Generator data and training: Haiku 5.5 distillation drafts judged by Sonnet 5.5 (owner approved); D4 SFT example builder with held-out test places; LoRA training script (the owner ran it on Colab; reworked twice for T4 out-of-memory: batch 1 × 16 accumulation, 2,048-token cap that skips instead of truncating) | `ml/src/sidequest_ml/generator/sft_data.py`, `ml/training/sft_generator.py`, `ml/src/sidequest_ml/data/draft_quests.py` |
| 2026-12-08 | Claude Code (Opus 5.5) + Claude API | E6 generator comparison (GPU generation script, Claude Haiku condition, scoring for validity, grounding, safety, novelty, quality, diversity, throughput); E8 error analysis with figures and annotated failures | `ml/training/e6_generate.py`, `ml/src/sidequest_ml/generator/e6.py`, `ml/src/sidequest_ml/eval/error_analysis.py`, `docs/results/e8_*` |
| 2026-12-08 | Claude Code (Opus 5.5) | Web app MVP wired to Supabase and the live API: email + password sign-in and username, feed (Today's pick and More for you), Why sheet, quest detail with save/start/rate, post a quest through the safety check; deployed to Vercel. Bugs found by an end-to-end browser test: ambiguous author join and non-existent `lat`/`lng` columns on quest detail; blank production site because Vercel skips `node_modules` asset folders (build script moves them) | `apps/mobile/src/`, `apps/mobile/scripts/build-web.sh`, `apps/mobile/vercel.json` |
| 2026-12-08 | Claude Code (Opus 5.5) | Generation pipeline script (retrieve → generate → schema → grounding → safety → novelty → quality → reviewable SQL); README, SETUP, DESIGN_DECISIONS, requirements update | `ml/src/sidequest_ml/generator/pipeline.py`, `README.md`, `SETUP.md`, `docs/DESIGN_DECISIONS.md`, `requirements.txt` |
| 2026-12-08 | Claude Code (Opus 5.5) + Claude API | Scored the author's Colab LoRA run for E6 (Haiku 5.5 quality judge), fixed a path bug in `e6 score`, reran E8, wrote the E6 results into the docs | `docs/results/e6_generator.json`, `docs/results/generator_training.json`, `README.md`, `docs/*` |
| 2026-12-08 | Claude Code (Opus 5.5) | Explore and Passport screens from the mockups, wired to real data (published quests and map coordinates; the user's saved/active/completed quests, ratings and stats); quest detail now stores save/start/complete in `user_quests` and ratings in `logs`; turned off Vercel's automatic GitHub deploys after one replaced the live site with an empty build; place search when posting covers all Durham places plus any Durham address via OpenStreetMap Nominatim (a new place is created on publish), and Explore search lists places with no quest yet; fixed a place scraped with the name "B" (Bonjour Banh Mi) | `apps/mobile/src/app/(tabs)/explore.tsx`, `apps/mobile/src/app/(tabs)/passport.tsx`, `apps/mobile/src/lib/userQuests.ts`, `apps/mobile/src/lib/placeSearch.ts`, `apps/mobile/src/app/post.tsx`, `supabase/seed/10_catalog.sql`, `vercel.json` |
| 2026-12-08 | Claude Code (Opus 5.5) | Fixed live publishing (quality judge crashed on missing credentials; now fails open on any error; embedder failure sends the quest to review; 500s keep CORS headers; `/health?deep=1` diagnostics). Spin-offs from the mockups: "Spin-off of" banner and Original/Changed step tags on quest detail, spin-off form prefilled from the original, all-spin-offs list | `services/api/app/`, `apps/mobile/src/app/quest/[id].tsx`, `apps/mobile/src/app/post.tsx`, `apps/mobile/src/app/spinoffs/[id].tsx` |
| 2026-12-08 | Claude Code (Opus 5.5) | Live-post safety gap found by the author (a cliff-jumping quest was published): new rules for jumping off cliffs/ledges/roofs/bridges and self-described danger (0 false flags on the 199 catalog drafts), and an LLM safety label added to the publish judge (unsafe → rejected, caution → review) | `ml/src/sidequest_ml/safety/rules.py`, `services/api/app/judge.py`, `services/api/app/routes/publish.py` |

## How the AI tools were used

- **What Claude Code generated:** almost all code (data pipeline, models, experiments, API, app screens) and the
  first drafts of the docs, working from a planning document the author and Claude wrote together at the start
  (`APP_BLUEPRINT.md`: product spec, build order and experiment plan; internal, not part of the submission). Every generated file starts with an attribution comment.
- **What the owner decided or changed:**
  - **Product:** public accounts with instant follow; email + password sign-in; no fake seed users; a small
    catalog.
  - **Models:** Haiku 5.5 for the simulator and judges.
  - **Retrieval:** dense retrieval only, after E5.
  - **Safety data:** AI safety labels with an author spot check.
  - **Safety policy:** the rubric clarification (trespassing, climbing and drinking-as-the-goal are unsafe) and
    finalizing on 19 spot-check labels.
  - **Labels:** reviewed all 199 catalog drafts (57 published) and 35 blind safety labels.
  - **GPU work:** ran the LoRA fine-tune and the E6 generation on Colab.
- **What had to be debugged or reworked:**
  - The first Supabase reset failed on a dashboard-only function and a photo-limit trigger.
  - The quest drafter was rewritten (v2) to skip weak places after many ungrounded drafts.
  - E4 showed our personalized ranker losing to popularity, which led to the crowd feature (ITERATIONS #1).
  - E5 showed hybrid search and reranking hurting, so we reversed the planned design (ITERATIONS #2).
  - The safety classifier ran out of memory on Apple MPS (moved to CPU and float32).
  - The LoRA script ran out of memory on a T4 twice.
  - The planning document was accidentally emptied by a commit and restored from git.
  - The app's quest detail query and the Vercel deploy were broken until an end-to-end browser test caught them.
- **AI as a data source (disclosed in `docs/DATASET.md`):**
  - Claude drafted the catalog quests (each reviewed by the author).
  - Claude generated and labeled the safety set (35 checked by the author).
  - Claude graded the E5 relevance labels.
  - Claude role-plays the E4 personas.
  - Claude is the quality and caution judge.

## Datasets, models and libraries

- **Data:**
  - OpenStreetMap via Overpass (ODbL; © OpenStreetMap contributors)
  - City of Durham open data (ArcGIS)
  - Duke University events calendar (public listings)
  - Yelp Open Dataset (Yelp dataset license; academic use; raw files not redistributed)
- **Pretrained models:**
  - `sentence-transformers/all-MiniLM-L6-v2`, plus the ONNX version via `fastembed`
  - `BAAI/bge-small-en-v1.5` and `intfloat/e5-small-v2` (E5 comparison)
  - `cross-encoder/ms-marco-MiniLM-L-6-v2` (E5 rerank)
  - `microsoft/deberta-v3-small` (safety classifier)
  - `Qwen/Qwen2.5-1.5B-Instruct` (generator base)
  - Claude Haiku 5.5 and Claude Sonnet 5.5 via the Anthropic API
- **Libraries:**
  - ML: PyTorch, Hugging Face Transformers, PEFT, sentence-transformers, scikit-learn, NumPy, pandas, Streamlit
  - API: FastAPI
  - App: Expo, React Native, Expo Router, NativeWind, supabase-js
  - Data and hosting: Supabase (Postgres, pgvector)

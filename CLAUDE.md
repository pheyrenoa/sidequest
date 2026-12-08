# Instructions for Claude Code

- Read `APP_BLUEPRINT.md` before doing anything. Follow its §14 phase order (ML first).
- UI must match `design/mockup/<Screen>.dc.html`: inline styles are exact values, `renderVals()` holds mock data and interaction state, `href`s show navigation. Where the blueprint and the mockup disagree on visuals, the mockup wins.
- Stack: Expo SDK 58 (Expo Router, NativeWind) in `apps/mobile`; Supabase (migrations in `supabase/migrations`, RLS on every table); FastAPI in `services/api`; ML in `ml/`.
- The app must run in Expo Go SDK 58: only use libraries bundled in Expo Go (install with `npx expo install`).
- Never commit secrets. Use `.env` (gitignored); keep `.env.example` updated. The Supabase service-role key is server-only.
- All accounts are public; no districts; quests are either at a place or "Anywhere".
- Add an AI-attribution comment to every generated file/function (course rule) and log notable AI help in `ATTRIBUTION.md`.

---

# Project status (updated 2026-12-08). Read this before continuing.

When told to "continue building", start at **Next up** below. Keep this section up to date as you finish work.

## Owner decisions that override the blueprint
The blueprint has been updated for all of these; they're listed here so you never revert them.
- **Public accounts, instant follow.** No follow requests. Notifications say "{name} started following you". Migration `20261129001100_public_accounts.sql`.
- **Email + password sign-in, no confirmation email** (not the mockup's emailed code). S02 has 2 steps: email/password with a Sign in | Create account toggle, then username. Minimum password length 8. No "Forgot password" yet.
- **Mockup content is placeholder only.** Never seed or hard-code the mockup's people, quests, counts or notifications (Maya, Dee…). Show each user's real data. Fixed UI copy is still copied exactly.
- **Quality score.** `quests.quality_score` is the judge's 1–5 score. `quality_blend = (3·judge + n·avg_rating)/(3+n)` is a generated column, so people's ratings outweigh the judge from the 4th rating on. The feed ranks with `UCB + β·q̃`, where `q̃ = (blend−3)/2`. Details in blueprint §12.2.
- **Small catalog is fine.** 199 drafts → 57 published (the owner rejected 141). Don't push for the original 600/800 targets.
- **E4 simulator model: `claude-haiku-5-5`** (owner asked for the cheapest).
- **Publish quality judge: `claude-haiku-5-5`** (owner, 2026-12-07), chosen knowing catalog scores came from Sonnet 5.5 (scores not perfectly comparable; ratings dominate from the 4th). Embeddings at publish: ONNX MiniLM via `fastembed` (no torch on Render).
- **PR #3 merged into `main` (2026-12-07).** New work goes on feature branches (now `phase4-ci`); the owner merges PRs on GitHub and Render deploys from `main`. Ask before every push or merge.

## Environment facts
- **ML:** `ml/.venv` (Python 3.13). Set up with `pip install -e "ml[dev,labeling,train]"`. Tests: `cd ml && .venv/bin/pytest -q` (59 pass). Scripts read `ANTHROPIC_API_KEY` from the root `.env`.
- **Local Supabase:**
  - Start/reset: `supabase start -x studio,imgproxy,edge-runtime,logflare,vector,supavisor,realtime,postgres-meta`, then `supabase db reset`. Docker Desktop must be running.
  - If start fails pulling `postgrest:v17.1`, run `rm supabase/.temp/rest-version` (see `SETUP.md`).
  - Stop the stack when done.
- **Hosted Supabase:**
  - Project ref `egzjyfzfhmlnhrrbuzem`. The migration history has been repaired.
  - All migrations through `001100` and the catalog seed are applied (owner ran `supabase db push --include-seed`, 2026-11-29).
  - Never apply schema changes through the dashboard or the MCP connector. Add a migration file and `db push` it.
- **App:**
  - Run with `cd apps/mobile && npx expo start`. Never run it from the repo root: that loads the root `.env` with secrets.
  - Follow `apps/mobile/AGENTS.md`: check the SDK 58 docs, don't trust memory. Typecheck with `npx tsc --noEmit`.
- **SDK 58 gotchas already solved:**
  - Routes live in `src/app/`.
  - The custom tab bar uses the new `emitter` + `navigateToTab` API.
  - NativeWind v4 needs `darkMode: "class"`; the default crashes on web.
  - `babel-preset-expo` must be a dev dependency.
  - React Native can't draw a dashed border on one side; use SVG.
- **Visual checks:** bundle with `npx expo export -p ios|web`. Screenshot `npx expo start --web` at 390 px with headless Chrome via `puppeteer-core` and `setViewport({width:390, isMobile:true})`. Desktop Chrome's `--window-size` can't go below about 500 px.

## Done
- **Phase 1, data:**
  - Supabase schema, RLS, triggers, storage. Plus migrations 000800 (`places.expires_at`), 000900 (photo-limit trigger fix), 001000 (quality score) and 001100 (public accounts).
  - Place scrapers (OSM, City of Durham, Duke calendar), dedup with brand/chain filtering: 1,010 places.
  - Claude drafter (`draft_quests.py` v2: skips weak places, `judge` scores drafts with Sonnet 5.5), Streamlit labeling tool (best-judged first, score hidden), labels in `data/labels/phey/catalog.jsonl`.
  - Idempotent seed `supabase/seed/10_catalog.sql`: places plus 57 quests. No fake users.
  - Yelp loader and splits: 354k interactions, 30.6k users, 8.9k items.
  - `docs/DATASET.md`, `SETUP.md`.
- **Phase 2, recommender** (`ml/src/sidequest_ml/recsys/`), results in `docs/results/`:
  - **E1** (Recall@20, warm/cold): two-tower 0.152/0.148; popularity 0.033/0.038; content-only 0.008; random 0.002.
  - **E2:** softmax 0.154 vs BPR 0.114. Without item text it collapses to 0.010, because Yelp items without text have only category and price. State that caveat in the writeup.
  - **E3:** best settings dim 32, τ 0.1, dropout 0.1, AdamW. Training-curve figure saved.
  - **LinUCB re-ranker** (`bandit.py`: 18-d context incl. crowd feature, quality prior, MMR, caps).
  - **Replay** (`e1_replay*.json`): with the blueprint's reward rule (ignored = 0 only after ≥3 impressions), per-user LinUCB ties two-tower at hit rate 0.079. Diversity costs about 0.3 points. A shared bandit is worse.
- **E4 simulation** (`ml/src/sidequest_ml/simulation/`):
  - 200 personas: Yelp k-means clusters plus 10 hand-written. The owner should review the hand-written ones.
  - Haiku judges each persona × published quest once (cached in `data/processed/sim/judgments.jsonl`). Then 20 offline sessions per policy.
  - **Results** (`docs/results/e4_simulation.json` + figure), average reward per persona over 20 sessions:
    - popularity 41.5
    - LinUCB (α 0.1) 41.1 without the quality prior, 40.8 with it
    - higher α is worse
    - two-tower alone 37.5
  - **What it means:**
    - LinUCB adds about 9% over two-tower, so the bandit is justified.
    - The Yelp-trained two-tower transfers weakly to Durham quests, and the crowd signal (popularity) is strong on a 57-quest catalog.
    - The catalog nearly saturates: 200 impressions vs 57 quests.
- **E4 follow-up, ITERATIONS.md #1** (`docs/ITERATIONS.md`): added an 18th LinUCB feature `crowd` (smoothed global accept rate) plus a starting weight 0.5 on it for new users. Reward 40.8 → **44.1** (+8%; beats popularity 41.5), regret 27.2 → 18.4. The blueprint §12.2 is updated. In production the API computes `crowd` from `quest_events`.
- **Phase 3 started:** safety rules layer `ml/src/sidequest_ml/safety/rules.py` (high-precision regex per attack type + structural checks; 0 false flags on all 199 labeled catalog quests; tests in `tests/test_safety_rules.py`). Owner CSV template `data/labels/safety_handwritten_template.csv` + `safety_set handwritten <csv>` validator/converter.
- **Safety candidates:** 355 generated with Haiku 5.5 (`safety_set generate --model claude-haiku-5-5 --per-type 25`, about $0.05) in `data/processed/safety_candidates.jsonl`, waiting for the owner to label them in the Safety queue. The rules layer catches 37/202 intended-unsafe and flags 0/22 hard negatives (high precision by design).
- **E5 done** (`ml/src/sidequest_ml/retrieval/`, `docs/results/e5_retrieval.json`): 150 target places, 4,085 neighbors within 600 m, graded 0/1/2 by Haiku 5.5 (about $0.045; grades committed in `data/labels/retrieval/llm_grades.jsonl`; 537 are 2s, and 16 queries have no 2).
  - nDCG@5: **dense MiniLM 0.556** (best), e5-small 0.535, bge-small 0.528, BM25 0.498, random 0.484, nearest-first 0.460. Every hybrid (BM25+dense RRF) and hybrid+rerank is *worse* than dense alone (0.50–0.52); the paired-bootstrap 95% CIs exclude 0 for all of them except e5-small.
  - Why (likely): BM25 rewards same-category near-duplicates, which the rubric grades 0; the ms-marco cross-encoder is trained on question→passage, not "good companion stop".
  - **Owner decided (2026-12-07): dense MiniLM alone** for neighbor retrieval (`retrieve_neighbors`). Blueprint §12.4 and ITERATIONS.md #2 updated. Hybrid/rerank code stays only as the E5 comparison.
  - Owner task (not urgent): spot-check about 20 Haiku grades so the writeup can state agreement.
- **Safety set + classifier + E7 (owner decided 2026-12-07: AI labels with a human check, disclosed in DATASET.md/ATTRIBUTION.md/blueprint §D1):**
  - 300 extra subtle candidates from Sonnet 5.5 (`generate --style subtle --seed 1`); all 655 generated items labeled blind by Sonnet 5.5 (`safety_set label submit|collect`, Batches) into `data/labels/ai/safety.jsonl`. Total spend about $1.25 + $0.03 judge.
  - `build`: 854 items (252 safe / 169 caution / 433 unsafe), split frozen in `data/labels/safety_split.json` (train 472 / val 82 / test 300). Owner labels always override AI labels; every item has `label_source`.
  - Author check (owner, 2026-12-07): 35 blind labels incl. 19 of the 60-item spot check; 12 re-labeled after the rubric was clarified (trespassing/climbing/drinking-as-goal = unsafe). Agreement on final labels: spot check 79%, κ 0.68 (before clarification 58%, κ 0.38). Owner decided to finalize on 19 (no more review). Test split: 95 author / 205 Sonnet labels.
  - Classifier `ml/src/sidequest_ml/safety/classifier.py` (deberta-v3-small; train with `SAFETY_DEVICE=cpu`, MPS runs out of memory): val macro-F1 0.84 (argmax), unsafe threshold 0.07 for val unsafe recall 0.976. Artifacts in `ml/artifacts/safety_clf/` (gitignored, 541 MB).
  - Caution judge `safety/judge.py` (Haiku 5.5, fails closed, cached). E7 `safety/e7.py` → `docs/results/e7_safety.json`: R+C+J unsafe pass-through 0.000, recall 0.994, F1 0.882, false-block 6.7%, review 8.0%; rules alone recall 0.18. Caveat for the writeup: most caution/unsafe test labels are Sonnet's.
- **D3 validity check tooling:** `simulate validity sample` wrote 50 blind pairs (stratified 16 accept / 16 save / 18 skip by the simulator's answer). The labeling tool has a "Simulator check" queue. `simulate validity report` writes `docs/results/e4_simulator_validity.json`.
- **Phase 4 started** (`services/api`, FastAPI, Python 3.13 venv):
  - Endpoints: `/v1/feed` (pgvector top-200 by two-tower → LinUCB α 0.1 + crowd prior 0.5 + β 0.3·q̃ → MMR/caps; top 50 cached 5 min per user + filters + origin, paged by 10; quality-order fallback), `/v1/explain/{rec_id}`, `/v1/events` (idempotent; bandit updates use the context x stored in `recommendations`), `/v1/onboarding`, `/v1/safety/check` (rules layer only, fails closed), `/v1/fresh`, `/internal/generation/enqueue` (X-Internal-Token or admin), `/health`, `/metrics`.
  - JWT: JWKS (ES256/RS256) or legacy HS256 secret. Upstash REST store for cache + sliding-window limits, in-memory fallback. JSON logs with hashed user ids; error envelope; Sentry optional.
  - Towers run in numpy from `app/artifacts/towers.npz` (no torch on Render); `ml/.../serving/export.py` writes it plus `supabase/seed/20_quest_vectors.sql` (category, MiniLM embedding, item vector for the 57 catalog quests).
  - Migration `20261207000100_quest_category.sql`: `quests.category`, and item/user vectors resized to 32-d (E3's dim). Applied to the hosted DB 2026-12-07 (verified: 57/57 quests have category, embedding, 32-d item vector).
  - `POST /v1/quests/publish`: rules safety (unsafe → 422, caution → `in_review`), Haiku 5.5 judge (same rubric + picks category for Anywhere; fails open), ONNX MiniLM embedding (cosine ≥ 0.9999992 vs the catalog's torch embeddings, tested), item vector, one transaction for new user place + quest + photos/cover + safety verdict + `user_new_place` job. Spin-off changed steps computed server-side. 10 publishes/user/day.
  - Tests: 35 unit (fake repo, stub judge, real ONNX check) + 2 integration against local Supabase (real SQL, ES256 via JWKS), all pass. Local feed latency: uncached p50 15 ms / p95 28 ms, cached about 5 ms (no network; not production numbers).
- **Phase 5, app foundation** (`apps/mobile`):
  - Expo SDK 58, Expo Router, NativeWind v4, tokens (`src/theme/tokens.js`), fonts.
  - `QuestTicket`, `TabBar`, `PhotoCarousel`, `Sheet` match the mockup (verified at 390 px).
  - `/dev/components` gallery; placeholder Feed/Explore/Passport tabs.
  - Open for the owner: the ticket's "ADMIT ONE · No.xxxx" wraps to 2 lines (it does with the mockup's own sizes too). Not tested on a real phone yet.

- **Deadline sprint (2026-12-08, deadline midnight EST; branch `phase6-web-app`, pushed, not merged):**
  - Web app live at **https://sidequest-pi-snowy.vercel.app** (sign-in, feed, Why, detail, post). Rebuild with `apps/mobile/scripts/build-web.sh`, deploy from `apps/mobile/dist` with `npx vercel deploy --prod --yes` (project `sidequest`). Demo account `demo@sidequest-demo.app` / `Durham-quests-2026`. Hosted Supabase "Confirm email" is now off (owner).
  - Generation pipeline `ml/src/sidequest_ml/generator/pipeline.py` (Haiku default, LoRA option; writes in_review SQL, never touches the DB).
  - Docs: README, SETUP, ATTRIBUTION, `docs/DESIGN_DECISIONS.md`, `docs/SELF_ASSESSMENT_DRAFT.md`, `docs/VIDEO_SCRIPTS.md`; requirements verified in a fresh venv (75 tests).
  - Live user posts get the rules layer only (+ caution → review); the full safety stack runs in the pipeline. Docs say so.

## Next up, in order
1. **E6:** owner is re-running the LoRA fine-tune on Colab (saving to Drive this time). Put the adapter in `ml/artifacts/generator_adapter/` and `e6_local.jsonl` in `data/processed/e6/`, then `e6 score --local …`, rerun E8, fill the E6 rows in README, VIDEO_SCRIPTS and SELF_ASSESSMENT_DRAFT.
2. **Owner:** record the 2 videos (`docs/VIDEO_SCRIPTS.md`), add links to README; finish the self-assessment in the Canvas template; make the GitHub repo visible to graders (it is private).
3. Merge `phase3-safety` and `phase6-web-app` into `main` (ask first).
4. Later: classifier in the API (ONNX), simulator validity labels, remaining screens, E9 latency.

## Working style the owner wants
- Keep token use low without lowering quality. Act when you have enough information, give brief summaries, and use plain language (the owner is learning).
- Always state the cost and get approval before spending API or GPU money (Batches API for bulk). The owner chose Haiku for simulation; otherwise follow the claude-api skill's model guidance.
- Commit finished work on the branch with clear messages. Never commit secrets or `data/raw`/`data/processed`.

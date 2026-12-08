<!-- AI-assisted: Claude Code; reviewed/modified by Phey. -->
# Setup

How to run Sidequest locally, reproduce every experiment, and deploy. The fastest way to *see* it is the web app
in the README Quick Start; everything below is for running or rebuilding it yourself.

Contents: prerequisites · secrets · Supabase (local + hosted) · ML data · experiments E1–E8 · generator (LoRA on a
GPU) · generation pipeline · API · app (phone + web) · web deploy.

## Prerequisites

- Node ≥ 22.13, Python 3.13 (3.11+ works), Docker Desktop, Supabase CLI (`supabase --version`)
- For the generator fine-tune only: a CUDA GPU with ≥ 16 GB (a free Colab T4 works)
- Expo Go (SDK 58) on your phone

## Secrets

Copy `.env.example` to `.env` in the repo root and fill in values. `.env` is gitignored; never commit it.

- `ANTHROPIC_API_KEY`: used by the scripts in `ml/` (quest drafting, judges, simulator, safety labels, generator)
  and by the API's publish quality judge. The ML scripts read it from `.env` automatically. It never goes in
  Supabase or in the app; the FastAPI service gets it as a Render environment variable.
- Anything starting with `EXPO_PUBLIC_` is bundled into the app and visible to anyone. Never put secret keys there.

## Local Supabase

```bash
supabase start          # first run downloads the Docker images (a few minutes)
supabase db reset       # re-runs every migration + loads supabase/seed/*.sql (the place catalog)
supabase stop           # stops the containers (Docker shows them as "supabase_*_sidequest")
```

The local stack is a private copy on your laptop; it never touches the hosted project. `supabase status` prints the
local URL and keys.

**If `supabase start` fails with "failed to pull … postgrest:v17.1 … not found":** after `supabase link`, the CLI copies
the hosted project's service versions into `supabase/.temp/`, and the hosted PostgREST version has no Docker image
for CLI 2.117. Delete the cached version and start again (this only affects the local stack; `link` rewrites it):

```bash
rm supabase/.temp/rest-version && supabase start
```

Updating the CLI (`brew upgrade supabase` or `npm i -g supabase`) may also fix it.

## Hosted Supabase project

Project ref: `egzjyfzfhmlnhrrbuzem` (dashboard: `https://supabase.com/dashboard/project/egzjyfzfhmlnhrrbuzem`).

### One-time: link the repo

```bash
supabase link --project-ref egzjyfzfhmlnhrrbuzem    # asks for the database password
```

### One-time: fix the migration history (do this before the first `db push`)

The first seven migrations were applied to the hosted project through the claude.ai connector, which recorded them
under different version numbers (`20261129013356` … `20261129013713`, plus `revoke_rls_auto_enable`, which the repo
keeps inside `20261129000600`). The schema is identical; only the history labels differ. Relabel them so the CLI
knows they're applied. `migration repair` only edits the history table, not your tables or data.

```bash
supabase migration repair --status reverted 20261129013356 20261129013435 20261129013505 20261129013541 20261129013548 20261129013615 20261129013648 20261129013713
supabase migration repair --status applied 20261129000100 20261129000200 20261129000300 20261129000400 20261129000500 20261129000600 20261129000700
supabase migration list    # 000100–000700 on both sides; only newer ones local-only; no 01335x rows
```

If `migration list` looks different from that, stop and check before pushing.

### Every time: push new migrations

```bash
supabase migration list    # see what's local-only
supabase db push           # applies the local-only migrations (asks to confirm)
supabase db push --include-seed   # also loads supabase/seed/*.sql (the catalog); do this once places + quests are exported
```

Don't apply schema changes through the dashboard or the claude.ai connector: they get their own version numbers and
the history drifts again. Add a file in `supabase/migrations/` and `db push` it.

### Auth settings to set in the dashboard

`supabase/config.toml` only configures the local stack. In the hosted project:

- **Auth → Providers → Email:** Email provider on, **Confirm email off** (sign-up logs the user in right away; no
  emails are sent).
- **Auth → Providers → Email → Password:** minimum length **8**.
- Later, for password reset: custom SMTP (Resend) under **Auth → Emails → SMTP Settings**.

## ML data pipeline

See `docs/DATASET.md`. In short:

```bash
cd ml && python3.13 -m venv .venv && .venv/bin/pip install -r ../requirements.txt && .venv/bin/pip install -e ".[dev,labeling,train]"
.venv/bin/python -m sidequest_ml.data.build_places
.venv/bin/python -m sidequest_ml.data.draft_quests submit      # then: collect, judge
.venv/bin/streamlit run labeling/app.py
.venv/bin/python -m sidequest_ml.data.export_seed --labeler phey
.venv/bin/pytest -q
```

After retraining the two-tower model (or editing the catalog), regenerate the serving artifacts. This needs the
`train` extra; it checks that the numpy towers match torch before writing:

```bash
cd ml && .venv/bin/python -m sidequest_ml.serving.export
# → services/api/app/artifacts/towers.npz and supabase/seed/20_quest_vectors.sql
```

## ML API (FastAPI, `services/api`)

```bash
cd services/api
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/pytest -q                                   # unit tests (in-memory DB)
cp ../../.env.example .env                            # fill in the API section only
.venv/bin/uvicorn app.main:app --reload --port 8000
```

- `DATABASE_URL`: local `postgresql://postgres:postgres@127.0.0.1:54322/postgres`; hosted: the Supabase
  session pooler URI (Dashboard → Connect). It's a service-role connection: keep it server-only.
- `SUPABASE_URL`: tokens are checked against `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`.
- Publish embeds quests with ONNX MiniLM (`fastembed`, ~90 MB download on first use into `services/api/.fastembed_cache`). Pre-download with `.venv/bin/python -m app.embedder` (use it as part of the Render build). The publish quality judge calls Claude Haiku 5.5, so `ANTHROPIC_API_KEY` must be set; tests never call it.
- Without `UPSTASH_REDIS_REST_*` the cache and rate limits are in memory (fine for one local process).
- Integration test against the local stack (after `supabase db reset`):
  `INTEGRATION_SUPABASE_URL=http://127.0.0.1:54321 INTEGRATION_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres INTEGRATION_PUBLISHABLE_KEY=<publishable key from supabase status> .venv/bin/pytest -q tests/test_integration.py`

## Experiments (E1–E8)

All commands run from `ml/` with the venv above; each writes its JSON (and figures) to `docs/results/`. Steps that
call the Claude API say so; their outputs are cached in `data/processed/` so reruns are free.

| Exp | What | Command(s) |
|---|---|---|
| data | Yelp proxy (download the Yelp Open Dataset JSON into `data/raw/yelp/` first) | `.venv/bin/python -m sidequest_ml.data.yelp` |
| E3 → E1 → E2 | tuning grid, baselines vs two-tower (warm + cold start), ablation | `.venv/bin/python -m sidequest_ml.recsys.experiments all` |
| replay | LinUCB offline replay on Yelp | `.venv/bin/python -m sidequest_ml.recsys.replay` |
| E4 | simulated personas (Claude Haiku 5.5 via Message Batches) then offline sessions | `.venv/bin/python -m sidequest_ml.simulation.simulate judge submit`, `… judge collect`, `… run` |
| E5 | neighbor retrieval (Haiku grades, about $0.05) | `.venv/bin/python -m sidequest_ml.retrieval.embedder_eval build`, `… judge`, `… run` |
| E7 | safety classifier + ablation (train on CPU on 8 GB Macs: `SAFETY_DEVICE=cpu`) | `.venv/bin/python -m sidequest_ml.data.safety_set build`, `SAFETY_DEVICE=cpu .venv/bin/python -m sidequest_ml.safety.classifier train`, `.venv/bin/python -m sidequest_ml.safety.e7` |
| E6 | generator comparison (needs the GPU outputs below) | `.venv/bin/python -m sidequest_ml.generator.e6 claude`, then `… e6 score --local ../data/processed/e6/e6_local.jsonl` |
| E8 | error analysis (after E6 scoring for the generator part) | `.venv/bin/python -m sidequest_ml.eval.error_analysis` |

The safety classifier weights (`ml/artifacts/safety_clf/`, 541 MB) and the generator adapter are not in git;
rerun the training commands to recreate them.

## Generator fine-tune (LoRA, GPU)

1. Build the D4 examples locally: `.venv/bin/python -m sidequest_ml.generator.sft_data` →
   `data/processed/sft/{train,val,test}.jsonl`.
2. On Colab (T4, 16 GB): upload `train.jsonl`, `val.jsonl`, `test.jsonl`, `ml/training/sft_generator.py` and
   `ml/training/e6_generate.py`, then `pip install peft accelerate`. Mount Google Drive and write outputs there,
   so a disconnected runtime doesn't lose them:
   ```bash
   python sft_generator.py --data /content --out /content/drive/MyDrive/sidequest/generator_adapter
   python e6_generate.py --test /content/test.jsonl --adapter /content/drive/MyDrive/sidequest/generator_adapter \
       --out /content/drive/MyDrive/sidequest/e6_local.jsonl      # resumable
   ```
3. Download the adapter to `ml/artifacts/generator_adapter/` and `e6_local.jsonl` to `data/processed/e6/`, then
   run E6 scoring above.

## Generation pipeline

Retrieve neighbors → generate → schema → grounding → safety → novelty → quality, for places with no quest yet.
It writes a log of every candidate and an idempotent SQL file of the accepted quests (status `in_review`) to
`data/processed/generated/`; nothing touches the database until you apply that file and approve the quests.

```bash
.venv/bin/python -m sidequest_ml.generator.pipeline --places 5 --n 2          # Claude Haiku generator, a few cents
.venv/bin/python -m sidequest_ml.generator.pipeline --generator lora --places 5 # LoRA adapter (GPU recommended)
psql "$DATABASE_URL" -f ../data/processed/generated/<run>.sql                   # after reading it
```

## App (phone and web)

```bash
cd apps/mobile
cp .env.example .env        # public Supabase URL/key + API URL only; never the service-role key
npm install
npx expo start              # scan the QR code with Expo Go (SDK 58); press w for the web version
npx tsc --noEmit            # typecheck
```

Run it from `apps/mobile`, never from the repo root (the root `.env` holds secrets).

## Web deploy (Vercel)

```bash
cd apps/mobile
./scripts/build-web.sh                       # expo export -p web → dist/ (+ moves assets Vercel won't upload)
cd dist && npx vercel link --yes --project sidequest && npx vercel deploy --prod --yes
```

The build is a single-page app; `vercel.json` sends every path to `index.html`. Vercel's uploader skips folders
named `node_modules`, which is where Expo puts font files, so the build script moves them to `assets/nm`.
Deploys are manual: the root `vercel.json` turns off Vercel's automatic deploys from GitHub, because those build from the
repo root, produce no app, and would replace the live site.

## API deploy (Render)

Web service, root `services/api`, Python 3, build `pip install -r requirements.txt && python -m app.embedder`,
start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Environment: `DATABASE_URL` (session pooler),
`SUPABASE_URL`, `ANTHROPIC_API_KEY`, `INTERNAL_API_TOKEN`, `ENV=prod`, optional `UPSTASH_REDIS_REST_URL`/`UPSTASH_REDIS_REST_TOKEN`, `SENTRY_DSN` and `CORS_ORIGINS`.
Check with `curl https://<service>.onrender.com/health?deep=true`.

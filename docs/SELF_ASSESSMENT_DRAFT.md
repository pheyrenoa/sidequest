<!-- AI-assisted: Claude Code (Opus 5.5) drafted this file; Phey reviews, edits and copies it into the Canvas template. -->
# Self-assessment draft (copy into the course template)

Claims map each rubric item to one piece of work (no item claimed twice for the same work). Evidence is
`file:line`; results are in `docs/results/`; datasets D1–D4 and experiments E1–E8 are defined in `docs/DATASET.md`.
**Before submitting:** fill in the ⏳ items, check each claim against the rubric wording, and write the reflection in
your own words.

## Machine learning (15 claims)

| # | Item | Pts | Evidence |
|---|---|---|---|
| 1 | Original dataset with substantial engineering | 10 | 1,010 Durham places from 3 scrapers with brand/chain filtering and fuzzy geo-dedup (`ml/src/sidequest_ml/data/build_places.py:37`, `data/dedup.py:27`); 199 Claude-drafted quests labeled in a custom Streamlit tool (`ml/labeling/app.py`); 854-item safety set with frozen splits and author agreement κ 0.68 (`data/safety_set.py`); `docs/DATASET.md` |
| 2 | Solo project | 10 | Single author (git history) |
| 3 | Deployed model as a working web app | 10 | https://sidequest-pi-snowy.vercel.app (feed ranked live by the two-tower + LinUCB API at https://sidequest-1-qfl8.onrender.com); `apps/mobile/src/app/(tabs)/feed.tsx`, `services/api/app/routes/feed.py:35` |
| 4 | Production-grade deployment (≥ 2 considerations) | 10 | Per-user sliding-window rate limits (`services/api/app/core/store.py:87`, `deps.py:28`); feed cache with 5-minute TTL in Upstash Redis or memory (`core/store.py:24,58`); JWT auth via JWKS (`core/auth.py`); JSON logs with hashed user ids (`core/logging.py`); `/metrics` (`core/metrics.py`); fail-closed safety; RLS on every table (`supabase/migrations/20261129000400_rls.sql`); CI (`.github/workflows/ci.yml`) |
| 5 | RAG with a custom retrieval pipeline | 10 | Dense neighbor retrieval feeding the generator prompt (`ml/src/sidequest_ml/retrieval/hybrid.py:70`, `generator/sft_data.py:63`); 3 embedders compared, BM25 (`hybrid.py:92`), RRF (`hybrid.py:119`) and a cross-encoder (`hybrid.py:124`) evaluated and rejected with paired bootstrap CIs (`retrieval/embedder_eval.py:135,145`); `docs/results/e5_retrieval.json` |
| 6 | Simulation-based evaluation | 7 | 200 personas, Haiku judgments cached, 20 offline sessions × 10 policy variants (`ml/src/sidequest_ml/simulation/simulate.py:213`); `docs/results/e4_simulation.json` + figure |
| 7 | Fine-tuned transformer LM | 7 | Qwen2.5-1.5B SFT on 272 D4 examples (`ml/training/sft_generator.py:90`, data `generator/sft_data.py:100`); E6 (`docs/results/e6_generator.json`): published rate 0.29 vs 0.03 for the best prompting of the base model; training curve `docs/results/generator_training.json` |
| 8 | Guardrails, ≥ 2 techniques, with measured impact | 7 | Rules (`safety/rules.py:85`) + DeBERTa classifier with recall-tuned threshold (`safety/classifier.py:65,99`) + LLM judge (`safety/judge.py`); ablation with bootstrap CIs (`safety/e7.py:49,59`): unsafe pass-through 0.77 → 0.00, recall 0.18 → 0.99 |
| 9 | Multi-stage ML pipeline | 7 | retrieve → generate → schema → grounding → safety → novelty → quality → SQL for review (`ml/src/sidequest_ml/generator/pipeline.py:146`); serving pipeline: vector retrieval → LinUCB → MMR (`services/api/app/ranking.py`) |
| 10 | Quantitative comparison of approaches | 7 | E1: random / popularity / content / two-tower, warm and cold (`recsys/experiments.py:94`), `docs/results/e1_recommender.json` |
| 11 | Ablation of ≥ 2 design choices | 7 | E2: item text on/off × softmax/BPR (`recsys/experiments.py:112`), `docs/results/e2_ablation.json` |
| 12 | Error analysis with visualization | 7 | `ml/src/sidequest_ml/eval/error_analysis.py:43,107,152`; `docs/results/figures/e8_*.png`, `docs/results/e8_failures.md` |
| 13 | Custom neural architecture (PyTorch) | 5 | Two-tower with LayerNorm/GELU/dropout towers (`ml/src/sidequest_ml/recsys/two_tower.py:27,30`), in-batch softmax with logQ (`two_tower.py:59`) |
| 14 | ≥ 2 eval-driven iterations | 5 | `docs/ITERATIONS.md` #1 (crowd feature, E4: 40.8 → 44.1), #2 (dense instead of hybrid, E5) |
| 15 | PEFT (LoRA) | 3 | `ml/training/sft_generator.py:90-91` (r 16, α 32, q/k/v/o, ~0.3% of weights trainable) |

**Backups:**
- Contextual bandit (`recsys/bandit.py:87`)
- Hyperparameter tuning (E3, `recsys/experiments.py:53`)
- Regularization: dropout, weight decay, early stopping (`recsys/train.py:4-5,35-40`)
- Training curves (`docs/results/figures/two_tower_training_curves.png`)
- Interpretable explanations (`services/api/app/ranking.py:47,51`, `/v1/explain`)
- LR schedule with warm-up (`recsys/train.py:4`)
- Train/val/test splits (DATASET.md)
- ≥ 3 metrics (Recall, NDCG, MRR, coverage, novelty)

## Following directions

- [x] README: What it Does, Quick Start, Evaluation
- [ ] README Video Links ⏳
- [x] SETUP.md
- [x] ATTRIBUTION.md
- [x] `requirements.txt` (verified in a fresh venv: 75 tests pass)
- [ ] Demo video ⏳
- [ ] Walkthrough video ⏳
- [ ] Self-assessment + reflection ⏳

## Cohesion

- **Unified goal:** stated at the top of the README.
- **Problem tied to papers:** README "Research this builds on".
- **Justified choices:** `docs/DESIGN_DECISIONS.md`.
- **Metrics that measure the objective:**
  - E4 measures reward on the real Durham catalog.
  - E7 measures unsafe pass-through, which is the "safely" in the goal.
  - E5 and E6 measure grounding and novelty of supply.
- **No superfluous parts:** DESIGN_DECISIONS #18.

## Reflection (write in your own words)

Prompts to answer:
- What surprised you? For example, popularity beating personalization in E4, and hybrid search losing in E5.
- What would you do with more time? For example, real users for the bandit, more author safety labels, and
  fine-tuning the towers on Durham data.
- How did AI tools help, and where did they need correcting?

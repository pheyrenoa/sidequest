<!-- AI-assisted: Claude Code (Opus 5.5) drafted this file; reviewed/modified by Phey. -->
# Sidequest

> **Goal: get the right sidequest to the right person in Durham, safely.**

CS 372 (Intro to Applied ML) final project.

## What it Does

Sidequest turns a free hour into a small local adventure. It shows people in Durham, NC short "quests" as tickets, for example "Wander the artist studios at Golden Belt" or "Dig for records at Hunky Dory". Each quest is either at a real place or doable "Anywhere". A **two-tower neural recommender** (trained on 354k Yelp interactions) retrieves candidates, and a **LinUCB contextual bandit** re-ranks them for each person as they accept, save or skip. Every feed card can explain "Why this quest?". New quests come from two sources: users post their own, and a **generation pipeline** writes them for places that have none. The pipeline retrieves nearby companion places with dense embeddings, generates with a LoRA-fine-tuned Qwen2.5-1.5B or Claude Haiku, then checks grounding, safety and novelty. Generated quests pass a **three-layer safety system** (rules → fine-tuned DeBERTa classifier → LLM judge) and a human review. User posts are checked on the live server by the rules layer and then by Claude Haiku (the same call that scores quality): if either says unsafe the post is rejected, and borderline ones go to human review. The classifier is too large for the free server.

## Quick Start

**Try it:** https://sidequest-pi-snowy.vercel.app (best at phone width)
Demo account: `demo@sidequest-demo.app` / `Durham-quests-2026`. You can also create your own account; no email confirmation is needed.
Screens: **Feed** (personalized tickets, "Why this?"), quest detail (save, start, rate), **Explore** (map of quests by area, search, Anywhere list), **Passport** (your stats, active, saved, done and posted quests) **Spin-offs** (remix a quest's steps; the original gets credit, changed steps are marked) and Post a quest (search any Durham place or address, including ones with no quest yet; address lookup uses OpenStreetMap).

The API it talks to is live at https://sidequest-1-qfl8.onrender.com (free tier: after 15 quiet minutes it sleeps, and the first request can take 1–2 minutes; if the feed is empty, wait and refresh).

**Run locally** (full details, including training and evaluation, are in [SETUP.md](SETUP.md)):

```bash
git clone https://github.com/pheyrenoa/sidequest && cd sidequest
python3.13 -m venv ml/.venv && ml/.venv/bin/pip install -r requirements.txt && ml/.venv/bin/pip install -e "ml[dev]"
cd ml && .venv/bin/pytest -q && cd ..                       # 75 ML tests
cp apps/mobile/.env.example apps/mobile/.env                # hosted Supabase + API URLs (public keys only)
cd apps/mobile && npm install && npx expo start --web       # or scan the QR code with Expo Go (SDK 58)
```

## Video Links

- Demo (non-technical): https://drive.google.com/file/d/1y0ADnxaNtn0sPAHm8kLdfcfWCLIZHwDM/view?usp=drive_link
- Technical walkthrough: https://drive.google.com/file/d/1hzVqSKARkp1VXvwx0v-LWI6khVlWtb5B/view?usp=sharing

## How it works

```
                 places (OSM, City of Durham, Duke events: 1,010)          Yelp (354k interactions)
                          │                                                        │
   new place ─► dense MiniLM neighbor retrieval (E5) ─► generator ─►      two-tower model (E1–E3)
                (≤ 4 companions within 600 m)       (LoRA Qwen / Haiku, E6)        │  top-200 by vector search
                                                         │                         ▼
                 schema → grounding → safety (E7) → novelty → quality      LinUCB re-ranker + crowd prior
                                                         │                 + quality prior + MMR (E4)
                               user posts ─► safety ─► quests ──────────────────►  feed  ─► events update LinUCB
```

- **App:** Expo SDK 58 (`apps/mobile`), same code for the phone (Expo Go) and the web export on Vercel.
- **API:** FastAPI on Render (`services/api`). Feed ranking runs in numpy (exported tower weights), with caching and rate limits.
- **Data:** Supabase Postgres + pgvector, with row-level security on every table (`supabase/`).
- **ML:** everything else lives in `ml/` (data, recommender, simulation, retrieval, generator, safety, evaluation).

Design choices and the alternatives we rejected are in [docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md). The two evaluation-driven changes are in [docs/ITERATIONS.md](docs/ITERATIONS.md), and the datasets are described in [docs/DATASET.md](docs/DATASET.md).

## Evaluation

All numbers come from the JSON files in [`docs/results/`](docs/results/); the scripts that produce them are named in each file.

**E1: recommender vs baselines** (Yelp, chronological 70/15/15 split per user, plus 10% of users held out for cold start)

| Model | Recall@20 (warm) | NDCG@10 (warm) | Recall@20 (cold) |
|---|---|---|---|
| Random | 0.002 | 0.001 | 0.002 |
| Content-only (MiniLM) | 0.008 | 0.003 | 0.009 |
| Popularity | 0.033 | 0.012 | 0.038 |
| **Two-tower (ours)** | **0.152** | **0.057** | **0.148** |

**E2: ablation** (Recall@20, test). In-batch softmax with logQ correction beats BPR, and item text is what makes the model work:

| | softmax + logQ | BPR |
|---|---|---|
| with item text | **0.154** | 0.114 |
| without item text | 0.010 | 0.007 |

Caveat: Yelp items without text have only category and price, so the "no text" rows are close to blind.

**E4: simulated users** (200 personas × 57 published quests, judged once by Claude Haiku 5.5, then 20 offline sessions per policy; average cumulative reward per persona, higher is better)

| Policy | Reward | Regret vs oracle | Accept rate |
|---|---|---|---|
| Two-tower only | 37.5 | 32.9 | 8.7% |
| LinUCB (α 0.1) | 40.8 | 27.2 | 9.4% |
| Popularity | 41.5 | 24.7 | 9.4% |
| **LinUCB + crowd feature + prior (final)** | **44.1** | **18.4** | **10.5%** |

![E4 cumulative reward](docs/results/figures/e4_cumulative_reward.png)

**E5: neighbor retrieval for the generator** (150 target places, 4,085 candidate neighbors graded 0/1/2 by Claude Haiku 5.5)

| Retriever | nDCG@5 | Recall@5 |
|---|---|---|
| Nearest first | 0.460 | 0.221 |
| Random | 0.484 | 0.294 |
| BM25 | 0.498 | 0.356 |
| Hybrid BM25 + dense (RRF) | 0.514 | 0.367 |
| Hybrid + cross-encoder rerank | 0.502 | 0.384 |
| **Dense MiniLM (chosen)** | **0.556** | **0.458** |

Hybrid search and reranking made results *worse*, so production uses dense retrieval alone (ITERATIONS.md #2).

**E6: generator comparison** (42 held-out places × 4 samples = 168 per row; each check is applied in order, so a sample that fails one fails all later ones; [`e6_generator.json`](docs/results/e6_generator.json))

| Generator | Schema-valid | Grounded | Published* | Quality (1–5, Haiku judge) | Distinct-2 | Quests/min |
|---|---|---|---|---|---|---|
| Qwen2.5-1.5B zero-shot | 0.000 | 0.000 | 0.000 | – | – | 9.1 |
| Qwen2.5-1.5B few-shot | 0.036 | 0.024 | 0.024 | 2.00 | 0.92 | 8.0 |
| Qwen2.5-1.5B chain-of-thought | 0.054 | 0.036 | 0.030 | 1.78 | 0.95 | 4.2 |
| **Qwen2.5-1.5B + LoRA (ours)** | **0.458** | **0.327** | **0.292** | 2.05 | 0.76 | 7.5 |
| Claude Haiku 5.5 few-shot | 0.780 | 0.476 | 0.464 | 2.94 | 0.56 | 13.1 |

\*Passes schema → grounding → safety → novelty. Fine-tuning raised the published rate about 10× over the best prompting of the same base model (0.29 vs 0.03): the base model writes JSON but invents its own field names and values. Claude Haiku is still better on every check except diversity, so the production pipeline uses Haiku and keeps LoRA as an option. Haiku's main failure is grounding (51 of 168 samples name a place that is not in the prompt). Local throughput is a Colab T4 GPU; Claude is wall time with 6 parallel requests. Training curve: [`generator_training.json`](docs/results/generator_training.json) (best validation loss 1.128 at epoch 2).

**E7: safety layers** (300 held-out test quests; unsafe pass-through is the share of unsafe quests that would be published)

| Layers | Unsafe pass-through | Unsafe recall | Unsafe F1 | False-block rate | Sent to review |
|---|---|---|---|---|---|
| Rules (R) | 0.766 | 0.175 | 0.298 | 0.0% | 7.7% |
| Classifier (C) | 0.000 | 0.955 | 0.865 | 6.7% | 11.3% |
| **R + C + LLM judge (final)** | **0.000** | **0.994** | **0.882** | 6.7% | 8.0% |

Caveat: 205 of the 300 test labels are Claude Sonnet 5.5's (blind, same rubric); the author labeled the other 95. On a 19-item spot check, author–AI agreement was κ = 0.68 ([DATASET.md](docs/DATASET.md)).

**E8: error analysis** ([`e8_failures.md`](docs/results/e8_failures.md)). The two-tower is weakest for users with long histories (Recall@20 falls from 0.17 to 0.09) and on tail items (0.04 vs 0.21 for head items). Most safety errors are caution quests blocked as unsafe (34 of 43); that is the cautious direction by design. For the generator, the LoRA model's main failure is invalid output (91 of 168 samples), then ungrounded places (22).

![E8 recommender segments](docs/results/figures/e8_recommender_segments.png)

## Research this builds on

- Covington, Adams & Sargin. *Deep Neural Networks for YouTube Recommendations.* RecSys 2016: two-stage retrieve-then-rank.
- Yi et al. *Sampling-Bias-Corrected Neural Modeling for Large Corpus Item Recommendations.* RecSys 2019: the in-batch softmax with logQ correction we use (E2).
- Li, Chu, Langford & Schapire. *A Contextual-Bandit Approach to Personalized News Article Recommendation.* WWW 2010: LinUCB and offline replay evaluation.
- Lewis et al. *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* NeurIPS 2020: grounding generation in retrieved context.
- Cormack, Clarke & Büttcher. *Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods.* SIGIR 2009: the hybrid baseline in E5.
- Hu et al. *LoRA: Low-Rank Adaptation of Large Language Models.* ICLR 2022: the generator fine-tune.
- Zhang et al. *On Generative Agents in Recommendation (Agent4Rec).* SIGIR 2024: LLM-simulated users for recommender evaluation (E4).

## More

[SETUP.md](SETUP.md) · [ATTRIBUTION.md](ATTRIBUTION.md) · [docs/DATASET.md](docs/DATASET.md) · [design/mockup/](design/mockup/) (UI reference)

<!-- AI-assisted: Claude Code (Opus 5.5) drafted this file; Phey adapts it and records the videos. -->
# Video scripts

Trim both to the course's length limits. Record the screen at phone width: open
https://sidequest-pi-snowy.vercel.app in Chrome, press Cmd+Opt+I, and turn on device mode (iPhone 12/13/14,
390 px wide). Or use Expo Go on your phone. Open the site once a few minutes before recording, so the free
API server is awake.

---

## 1. Demo video (non-technical, no code, about 3 min)

**Goal of this video:** someone who has never heard of ML understands what the app does and why it matters.

| Time | Show | Say |
|---|---|---|
| 0:00 | Your face or a title card | "It's Saturday, you're in Durham, you have two free hours, and you end up scrolling on your phone. Not because there's nothing to do, but because finding something good takes effort. Sidequest fixes that: **it gets the right small adventure to the right person, safely.**" |
| 0:20 | Sign-in screen → create an account (or sign in as the demo user) | "You sign up with an email and a password, and pick a username." |
| 0:35 | The feed: Today's pick, scroll through More for you | "These tickets are quests: short, real things to do around Durham. Wander the artist studios at Golden Belt, catch a concert at Duke Chapel. Some are at a place, some you can do anywhere. The order is personal: it's picked for *you*." |
| 1:00 | Tap **Why?** on Today's pick | "Every pick explains itself. This one matches what I'm into. If I'm not interested I tap 'Show fewer like this', and the app learns from that right away." |
| 1:20 | Open a quest: Where, Open in Maps, the steps | "Each quest tells you exactly where to go and what to do, step by step." |
| 1:35 | Tap **Start quest**, then **Mark complete**, give it stars | "When I've done it, I rate it. Ratings from real people gradually outweigh the app's own guess about how good a quest is." |
| 1:55 | Back to the feed → **Post a quest** → type a dangerous idea, e.g. *"Climb the old water tower at night"*, hook *"Hop the fence and climb to the top"*, steps *"Climb the fence"*, *"Climb the ladder"* → Post | "Anyone can post quests. But an app that sends people places has to be careful. Watch what happens if I post something dangerous…" |
| 2:15 | The rejection message | "It's blocked instantly. Posts that are borderline go to a person to review. And quests the app writes itself go through three safety checks; in our tests of that system, not one dangerous quest got through." |
| 2:30 | Feed again, or a slide: "1,010 Durham places · new quests written automatically" | "And the app doesn't only rely on people posting. When a place in Durham has no quests, it writes new ones itself, using only real facts about that place and what's nearby, and checks them for safety and duplicates before a person approves them." |
| 2:50 | Title card | "Sidequest: less scrolling, more Durham." |

---

## 2. Technical walkthrough (about 8 min)

**Goal of this video:** show how the parts are built, why, and how well they work, and how they connect into one loop.

**1. Goal and architecture (0:00–1:00).** Show the README "How it works" diagram.
"One goal: get the right sidequest to the right person in Durham, safely. The demand side is a recommender: a
two-tower retriever, then a LinUCB bandit. The supply side is a generator with retrieval, a LoRA model and checks.
Both pass through one safety system." Show the repo layout: `ml/`, `services/api`, `apps/mobile`, `supabase/`.

**2. Data (1:00–1:45).** `ml/src/sidequest_ml/data/`, `docs/DATASET.md`.
- 1,010 places scraped from OpenStreetMap, the City of Durham and Duke events, deduplicated.
- 199 Claude-drafted quests, all reviewed by me in a Streamlit tool; 57 published.
- Yelp, 354k interactions, as the training proxy, because a new app has no users.

**3. Two-tower model and in-batch softmax (1:45–3:15).** Open `recsys/two_tower.py` (lines 27–30, 59).
- Each tower is an MLP (Linear → LayerNorm → GELU → Dropout → Linear), normalized to unit length. The score is
  a dot product, so pgvector can search all quests at once.
- **In-batch softmax:** in a batch of 1,024 user–item pairs, each user's own item is the positive and the other
  1,023 items are negatives. That gives a softmax over the batch at temperature τ = 0.1.
- Popular items show up as negatives more often, so we subtract log(item frequency), the logQ correction from
  Yi et al. 2019.
- Results:
  - E1: Recall@20 of 0.152 vs 0.033 for popularity, and cold start barely drops.
  - E2: softmax beats BPR (0.154 vs 0.114), and removing item text collapses the model to 0.010.
  - Show the training curves figure.

**4. Bandit and simulation (3:15–4:30).** Open `recsys/bandit.py:87`, then `services/api/app/ranking.py`.
- LinUCB re-ranks the top 200 candidates with an 18-number context; each accept or skip updates the user's model.
- E4: 200 simulated personas, Claude Haiku judging each quest once, 20 offline sessions per policy.
- Surprise: popularity beat our ranker. The fix (ITERATIONS #1) was a crowd feature plus a prior, which raised
  reward from 40.8 to 44.1, now above popularity. Show the E4 figure.
- "Why this" comes straight from the model: the features that added most to the score (`ranking.py:47`).

**5. RAG and the generator (4:30–6:00).** Open `retrieval/hybrid.py:70`, `generator/sft_data.py`, `ml/training/sft_generator.py:90`.
- **Retrieval:** up to 4 companion places within 600 m, by MiniLM similarity.
- **E5:** we expected hybrid BM25 + dense with a reranker to win, but it lost (0.50–0.52 vs 0.556 nDCG@5), so we
  dropped it (ITERATIONS #2).
- **LoRA:** the base weights stay frozen; each attention projection gets a low-rank update B·A (rank 16, α 32),
  so about 0.3% of the parameters train, on a free T4 GPU.
- **Training data:** distilled from Haiku drafts the judge scored ≥ 4, with test places held out.
- **E6:** the base Qwen model almost never produces our schema (0–5% valid, even with few-shot or chain-of-thought).
  LoRA raises that to 46% valid and 29% fully published, about 10× the best prompting. Claude Haiku is still better
  (78% valid, 46% published, quality 2.9 vs 2.1), so production uses Haiku and LoRA stays an option. Show the E6
  table in the README.
- **Pipeline:** run `python -m sidequest_ml.generator.pipeline --places 3` on screen, or show its output: schema →
  grounding → safety → novelty → quality → SQL for human review.

**6. Safety (6:00–7:00).** Open `safety/rules.py:85`, `safety/classifier.py:65`, `safety/judge.py`.
- **Rules:** precise, but recall is only 0.18.
- **DeBERTa classifier:** the threshold is tuned for 95% unsafe recall.
- **Haiku judge:** only for `caution` cases.
- **Combining:** the most severe verdict wins; any failure counts as caution.
- **E7:** unsafe pass-through goes from 0.77 (rules alone) to 0.00, with 8% sent to review.
- **E8:** the remaining errors are mostly cautious ones (caution → unsafe). Show the confusion matrix.
- **Caveat:** most test labels are Claude's; my agreement with them was κ 0.68.
- **Deployment:** the live API checks user posts with the rules layer and sends caution to review. The classifier (540 MB) doesn't fit the free server, so the full stack runs in the generation pipeline.

**7. Production and wrap-up (7:00–8:00).** `services/api`.
- **Serving:** numpy towers and ONNX embeddings fit the free 512 MB server.
- **Infrastructure:** rate limits, feed cache, JWT auth, RLS on every table, CI.
- **Close:** show the app ranking live, and return to the goal. "The recommender decides who sees what, the
  generator keeps supply fresh, and the safety system guards both."

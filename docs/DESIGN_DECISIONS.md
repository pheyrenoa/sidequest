<!-- AI-assisted: Claude Code (Opus 5.5) drafted this file; reviewed/modified by Phey. -->
# Design decisions

Each decision serves the single goal: **get the right sidequest to the right person in Durham, safely.** For each one:
what we chose, what we compared it with, and the evidence. Numbers come from `docs/results/`.

## Recommender

**1. Two-tower retrieval + LinUCB re-ranking, not one model.**
A two-tower model can score every quest cheaply (one dot product each, served with pgvector), but it learns from
history and can't adapt within a session. LinUCB adapts to each accept or skip and explores, but it needs a short
candidate list. Splitting the work follows Covington et al. (2016). Evidence: in E4, two-tower alone scored
reward 37.5; adding LinUCB gave 40.8–41.1, and the final version scored 44.1.

**2. In-batch softmax with logQ correction, not BPR.**
Softmax uses every other item in the batch as a negative, and logQ removes the bias toward popular items that this
creates (Yi et al., 2019). E2: Recall@20 0.154 (softmax) vs 0.114 (BPR).

**3. Frozen MiniLM text embeddings as an item feature.**
New quests have no interaction history. Their text is the only signal, and it is also what lets a model trained
on Yelp transfer to Durham quests at all. E2: removing item text drops Recall@20 from 0.154 to 0.010. E1:
cold-start recall (0.148) is almost the same as warm (0.152).

**4. Yelp as a training proxy.**
A new app has no users. Yelp has 354k real choices between local activities, filtered to categories that map to
our taxonomy. The cost of this choice is weak transfer: on the Durham catalog the two-tower alone lost to
popularity in E4. We kept it as the candidate generator and let the bandit plus a crowd signal fix the ranking (next item).

**5. A crowd feature and crowd prior in LinUCB (ITERATIONS.md #1).**
E4 showed that popularity beat our personalized ranker on a 57-quest catalog. Adding a smoothed global accept rate
as an 18th context feature, with a starting weight of 0.5, raised reward from 40.8 to 44.1 and beat popularity
(41.5).

**6. Low exploration (α = 0.1).**
E4 sweep: α 0.1 → 40.8, 0.5 → 39.8, 1.0 → 39.2. With about 10 impressions per session, exploring costs more than it learns.

**7. Evaluation with simulated users (E4) as well as offline replay.**
Offline replay on Yelp can only score items a user actually saw. An LLM simulator (Claude Haiku 5.5 role-playing 200 personas) lets us compare policies on the real Durham catalog. Each persona judges each quest once and the judgment is cached, so new policies cost nothing to try. Limits: no fatigue or novelty effects within a session,
and the simulator is a model, not people. A 50-pair human check is set up (`simulate validity`).

**8. A quality prior blended with ratings.**
New quests start with a judge score (1–5). Once a quest has 4 or more ratings, people's ratings outweigh the judge: `(3·judge + n·avg_rating)/(3+n)`. This keeps ranking honest as real feedback arrives.

## Generator

**9. Dense MiniLM neighbor retrieval, not hybrid search or reranking (ITERATIONS.md #2).**
We expected BM25 + dense fusion with a cross-encoder reranker to win. In E5, every hybrid and reranked variant was worse than dense alone (nDCG@5 0.50–0.52 vs 0.556), and the bootstrap confidence intervals exclude zero. BM25 favors places of the same kind (two coffee shops), which the rubric grades as poor companions. The reranker is trained on question → passage, not "good second stop". We also compared embedders: MiniLM 0.556, e5-small 0.535, bge-small 0.528.

**10. LoRA fine-tune of a small open model, with Claude as a comparison and fallback.**
A fine-tuned 1.5B model costs nothing per quest and can be run anywhere, and LoRA (Hu et al., 2022) trains about 0.3% of the weights on a free T4. But our free Render server has no GPU. So the production pipeline defaults to Claude Haiku 5.5, and E6 compares the two (plus zero-shot, few-shot and chain-of-thought prompting of the base
model) on validity, grounding, safety, novelty, quality and throughput. Result: LoRA lifts the published rate from 3% (best prompting of the base model) to 29%, but Haiku reaches 46% with higher judged quality (2.9 vs 2.1), so Haiku stays the default.

**11. Distilled training data.**
The author published 57 quests, which is too few for supervised fine-tuning. We added Haiku-written drafts that the Sonnet judge scored 4 or higher, with no gimmick and no ungrounded claims. Test places are held out by place, so the model is never tested on a place it trained on.

**12. Checks in a fixed order: schema → grounding → safety → novelty → quality.**
Cheap, certain checks run first. Grounding rejects quests that name places not given in the context; this is the main way RAG reduces made-up facts (Lewis et al., 2020). Novelty (cosine < 0.85 to existing quests) keeps the catalog from filling with near-copies. Generated quests land as `in_review`; a person approves them.

## Safety

**13. Three layers: rules → classifier → LLM judge.**
- **Rules** are precise but miss most cases: recall 0.18, precision 1.0.
- **The classifier** (DeBERTa-v3-small) catches almost everything but over-blocks: recall 0.95, 6.7% false blocks.
- **The judge** (Haiku 5.5) only sees `caution` cases, which keeps it cheap. It raised unsafe recall to 0.994, with 0 unsafe pass-through, and cut the share sent to human review from 11% to 8% (E7).
- **The most severe verdict wins.**
- **Every failure fails closed:** an API error is treated as `caution`.
- **Where each layer runs:** the full stack runs in the generation pipeline. The live API checks user posts with the rules layer and then an LLM safety label (Claude Haiku, returned by the same call that scores quality, so it costs nothing extra), because the 540 MB classifier doesn't fit the free 512 MB server. Either layer saying unsafe rejects the post; caution sends it to human review; if the LLM call fails, the rules verdict alone applies. We added this after a test post ("jump over a cliff at night") passed the rules layer; the rules now also cover jumping off cliffs, ledges, roofs and bridges. Running the classifier in production (ONNX export or a paid instance) is future work.

**14. Tune for recall, not accuracy.**
The unsafe threshold (0.07) is set for validation unsafe recall ≥ 0.95. The owner agreed that blocking a fine quest is less harmful than publishing a dangerous one. E8 confirms where the errors go: 34 of 43 errors are caution
quests blocked as unsafe.

**15. AI-labeled safety data with an author check.**
Writing about 300 adversarial examples by hand wasn't feasible in the time available. Claude Sonnet 5.5 labeled 655 generated items blind, with the same rubric a human labeler uses. The author labeled 35 items blind; agreement on the 19-item spot check was κ = 0.68. Author labels override AI labels. This is disclosed in DATASET.md ATTRIBUTION.md.

## Product and serving

**16. Serve the towers in numpy, embed with ONNX.**
The free Render instance has 512 MB of memory, and torch alone is larger. The numpy towers reproduce the torch vectors to within 1e-4. ONNX MiniLM (`fastembed`) matches the catalog's torch embeddings at cosine ≥ 0.9999992.
Both are checked in tests.

**17. Expo for the phone and the web.**
One codebase runs in Expo Go on the owner's phone and as a web export on Vercel for graders.


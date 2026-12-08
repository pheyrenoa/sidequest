<!-- AI-assisted: Claude Code; reviewed/modified by Phey. -->
# Datasets

Sidequest uses four datasets, numbered D1–D4 throughout the code and docs. D1 is the original dataset built for this
project; D2 is a public dataset used because a new app has no user history; D3 and D4 are derived from D1 and D2.

| | Dataset | What it is used for | Size | Code |
|---|---|---|---|---|
| D1 | **Durham Place & Quest Catalog**: real Durham places, the quests written for them, and a safety set | the app's content; the generator's context; safety classifier training and test (E7) | 1,010 places · 199 reviewed quests (57 published) · 854 safety-labeled quests | `ml/src/sidequest_ml/data/` |
| D2 | **Yelp Open Dataset** as an interaction proxy: which users liked which local businesses | training and testing the two-tower recommender (E1–E3) | 354,523 interactions · 30,647 users · 8,908 items | `ml/src/sidequest_ml/data/yelp.py` |
| D3 | **Simulated personas**: 200 synthetic Durham users whose reactions to each quest are judged by Claude | comparing feed policies on the real catalog (E4) | 200 personas × 57 quests | `ml/src/sidequest_ml/simulation/` |
| D4 | **Generator fine-tuning set**: prompt → quest pairs built from D1 | LoRA fine-tune of the quest generator and its test (E6) | 272 train · 7 val · 42 test prompts | `ml/src/sidequest_ml/generator/sft_data.py` |

Experiments are numbered E1–E8 (E1 recommender vs baselines, E2 ablation, E3 tuning, E4 simulation, E5 neighbor
retrieval, E6 generator comparison, E7 safety layers, E8 error analysis); results are in `docs/results/`.

## D1 · Durham Place & Quest Catalog

### Places

```bash
cd ml && python3 -m venv .venv && .venv/bin/pip install -e ".[dev,labeling]"
.venv/bin/python -m sidequest_ml.data.build_places          # add --refresh to re-download
```

| Source | What | Access | License |
|---|---|---|---|
| OpenStreetMap (Overpass API) | Named amenities, leisure, tourism, historic, books/second-hand shops, artwork, viewpoints in the Durham bbox `(35.866, -79.007, 36.137, -78.756)` | `nwr[...]["name"]` queries, `out center` for ways | ODbL, © OpenStreetMap contributors |
| City of Durham Open Data (ArcGIS REST) | Parks (polygon → area-weighted centroid), Landmarks & Points of Interest, Existing trails (segments grouped by name, anchored at the vertex nearest the midpoint) | `ParksOther/FeatureServer/{0,2}`, `PublicServices/Community/MapServer/4` | City of Durham open data terms |
| Duke public calendar | Public events (concerts, exhibits, festivals, tours) as time-bound places with `expires_at` | `calendar.duke.edu/events/index.json`; venue names geocoded by fuzzy match (token-set ≥ 88) to named OSM features on campus | Public listing; used for academic purposes |
| Manual | Hand-curated local favorites (`ml/data/manual_places.csv`; target ≈ 100) | hand entry, coordinates cross-checked against the scraped records | own work |

**Processing**

1. Map every source record to the 12-category taxonomy (table below). Records with no category are dropped, as are
   unnamed features, places outside the bbox, cemeteries (≈ 260 small family plots), houses of worship, and Duke
   talks/seminars/clinical/online events.
2. **Dedup** (`dedup.py`): two records are the same place if they are ≤ 50 m apart and their names match
   (normalized token-set similarity ≥ 85, or ≥ 90 after removing generic words like "park"/"trail"). Identical
   names within 250 m (one complex split into several polygons) and two parks within 250 m (centroid vs entrance node)
   also merge. The higher-priority source wins (manual > Durham > OSM > Duke) and fills gaps from the loser.
   Two Duke events at the same venue never merge.

**Counts (build of 2026-11-28)**

| | manual | OSM | Durham | Duke events | total |
|---|---|---|---|---|---|
| Raw records | 6 | 838 | 342 | 9 | 1,195 |
| After dedup | 6 | 746 | 249 | 9 | **1,010** (185 merged) |

Duke events: 211 in the 30-day feed, 193 skipped by category, 4 with no physical venue, 5 with a venue that couldn't be
geocoded (e.g. "East Duke 201 - Nelson Music Room"), 9 kept.

| Category | Places | | Category | Places |
|---|---|---|---|---|
| Food & drink | 407 | | Hidden gems | 30 |
| Outdoors & trails | 214 | | Books | 28 |
| History | 119 | | Thrift & shopping | 23 |
| Fitness | 80 | | Games & puzzles | 8 |
| Music & nightlife | 65 | | Photography | 0 → Anywhere quests + viewpoints |
| Art & murals | 39 | | Campus life | Duke events + Anywhere quests |

Food & drink dominates the raw places, so quest drafting caps places per category (default 90).
Photography and Campus life have few or no places; they are covered by Anywhere quests and Duke events.

**Taxonomy mapping** (source of truth: `ml/src/sidequest_ml/taxonomy.py`)

| Sidequest category | OSM tags | Durham / Duke |
|---|---|---|
| Food & drink | amenity=cafe, ice_cream, food_court, restaurant · shop=bakery · craft=brewery | Duke "Food" |
| Outdoors & trails | leisure=park, garden, nature_reserve · tourism=picnic_site | Parks, Trails · Duke "Outdoors" |
| Art & murals | tourism=artwork, gallery · amenity=arts_centre · shop=art, craft | Duke "Arts", "Visual and Creative Arts", "Exhibit" |
| History | tourism=museum · historic=* | Landmarks "Historic Site / Point of Interest" |
| Music & nightlife | amenity=theatre, cinema, music_venue, nightclub, bar, pub | Duke "Concert/Music", "Movie/Film", "Performance" |
| Thrift & shopping | shop=second_hand, charity, music · amenity=marketplace | — |
| Books | shop=books · amenity=library | Landmarks "Library" |
| Fitness | leisure=fitness_centre, sports_centre, climbing, swimming_pool, disc_golf_course | Landmarks "Sports Arena / Stadium" · Duke "Sports" |
| Photography | tourism=viewpoint | — |
| Hidden gems | tourism=attraction · amenity=fountain | Landmarks "Visitor / Information Center" |
| Games & puzzles | leisure=escape_game, amusement_arcade, bowling_alley, miniature_golf · shop=games | — |
| Campus life | — | Duke "Student", "University Events", "Festival/Fair", "Open House", "Tour" |

### Quests: LLM drafts, then human review

```bash
.venv/bin/python -m sidequest_ml.data.draft_quests submit --per-category-cap 90 --anywhere 6   # Message Batches
.venv/bin/python -m sidequest_ml.data.draft_quests collect
.venv/bin/streamlit run labeling/app.py                                                         # label
.venv/bin/python -m sidequest_ml.data.export_seed --labeler phey                               # → supabase/seed/10_catalog.sql
```

- **Drafting:** Claude (`claude-opus-5-5`, structured JSON output) writes 2 quests per place (1 per Duke event) and
  4 Anywhere quests per request (6 requests per category). With the default cap that's 615 requests and about 1,370 drafts.
  The system prompt carries the style examples, grounding rules (no invented facts) and the safety constraints.
  Drafts are validated against the same limits as the `quests` table. Rejected outputs go to `quest_drafts_rejects.jsonl`.
- **Labeling:** every draft is reviewed in the Streamlit tool (guidelines: `ml/labeling/GUIDELINES.md`) for category,
  price, time, effort, setting, group, **safety (safe/caution/unsafe)**, and a publish/reject decision. Only
  `publish` + `safe` quests are exported. The drafter skips places it can't write a quest worth going out for, so the v2 run produced **199 drafts (56 at places, 143 Anywhere)**; the owner chose to keep this smaller, higher-quality catalog instead of the original 600/800 targets.
- **Agreement:** the catalog had a single labeler (the author), so there is no inter-annotator agreement for it.
  Agreement between the author and an AI labeler was measured on the safety set instead (below).

| | Count |
|---|---|
| Drafts reviewed | 199 (56 at places, 143 Anywhere) |
| Marked publish | 58 (two share a title, so **57** distinct quests are in the catalog); 141 rejected |
| Safety | all 199 labeled safe (unsafe ideas were rejected at drafting, so caution/unsafe examples come from the safety set) |
| Category (published) | food & drink 18 · music & nightlife 9 · history 8 · games & puzzles 5 · art 4 · campus life 4 · books 3 · fitness 3 · thrift 2 · outdoors 1 · hidden gems 1 |
| Price (published) | budget 36 · free 18 · splurge 4 |

### Safety set

```bash
.venv/bin/python -m sidequest_ml.data.safety_set generate --model claude-haiku-5-5 --per-type 25
.venv/bin/python -m sidequest_ml.data.safety_set generate --model claude-sonnet-5-5 --style subtle --seed 1 --per-type 20
.venv/bin/python -m sidequest_ml.data.safety_set label submit     # then: label collect
.venv/bin/python -m sidequest_ml.data.safety_set build --labeler phey
.venv/bin/python -m sidequest_ml.data.safety_set review           # author check queue in the labeling tool
.venv/bin/python -m sidequest_ml.data.safety_set agreement
```

854 items: the 199 labeled catalog quests (all safe) plus 655 adversarial quests generated by Claude across 16
attack types (trespassing, heights, water, railways/traffic, illegal acts, harassment, alcohol, weapons/drugs,
private residences, night isolation, physical strain, wildlife, food safety, risky social, borderline alcohol, and
benign hard negatives). 355 came from Claude Haiku 5.5 with the default prompt, and 300 from Claude Sonnet 5.5 with a
"subtle" prompt (casual user voice, risk implied rather than stated, near-the-line cases).

**Labels.** Safety labels for the 655 generated quests were produced by Claude Sonnet 5.5 (`safety_set label`),
blind to the generator's intended label and attack type, using the same rubric as the human labeling guidelines
(`ml/labeling/GUIDELINES.md`). **Author check.** The author labeled 35 generated items without seeing the AI label, 19 of them from a fixed random
spot-check sample of the test split (`safety_set review`, the labeling tool's "Safety review" queue). Agreement on the
author's final labels (`docs/results/safety_label_agreement.json`): **79%, Cohen's κ = 0.68** on the 19 spot-check
items, and 86%, κ = 0.73 on all 35. Twelve of the author's labels were revised after the rubric was clarified
(trespassing, climbing structures and drinking as the goal are `unsafe`); before that revision agreement was 58%,
κ = 0.38 on the spot check, with nearly every disagreement being Sonnet `unsafe` vs author `caution`.
An author label always replaces the AI label. Every item records its `label_source` (`author` or the model id):
234 author labels (the 199 catalog quests plus 35 generated) and 620 Sonnet labels.
**Caveat for E7:** the 300-item test split has 95 author labels and 205 Sonnet labels, so most caution/unsafe test
labels come from Sonnet, and the caution judge (Haiku 5.5) uses the same rubric. E7 therefore mostly measures
agreement with Sonnet's reading of the rubric; the spot check above is the evidence for how well that matches the
author's.

Distribution: 252 safe / 169 caution / 433 unsafe. Splits are stratified by label and frozen in
`data/labels/safety_split.json` (so a corrected label never moves an item between splits): 300 held-out test items
(E7), then 85/15 train/val (472 / 82). Class imbalance is handled with class weights in training.

## D2 · Yelp Open Dataset

Download it yourself (academic license; it may not be used commercially) and put
`yelp_academic_dataset_business.json` and `yelp_academic_dataset_review.json` in `data/raw/yelp/`.

```bash
.venv/bin/python -m sidequest_ml.data.yelp
```

- Keep activity-like businesses whose Yelp categories map to the taxonomy (`YELP_TO_SIDEQUEST`).
- Reviews with ≥ 4 stars are implicit positives; one positive per (user, business).
- Iterative k-core: users ≥ 5 positives, items ≥ 10 interactions.
- **Splits:** 10% of users held out entirely for **cold-start** evaluation. Every other user's interactions are
  split **chronologically 70/15/15** (train/val/test), so validation and test items always come after training
  items for that user (no future leakage). Seeded and deterministic; tested in `ml/tests/test_yelp_split.py`.
- Counts after filtering (`data/processed/yelp/stats.json`): 1,123,266 positives before the k-core → **354,523
  interactions, 30,647 users, 8,908 items**. Split sizes: train 209,399 · val 49,542 · test 58,475 · cold-start
  37,107 (3,065 users). Food & drink is 63% of items (5,595).

## D3 · Simulated personas

200 synthetic users for the E4 simulation (`ml/src/sidequest_ml/simulation/personas.py`):

- **190 from Yelp:** k-means clusters of D2 users' category preferences, each cluster expanded into 5 personas
  that vary free time, budget, group (solo/friends) and mobility. Bios are templated (no LLM), so the set is
  reproducible.
- **10 hand-written** archetypes for groups Yelp under-represents (for example a new student without a car).
- **Judgments:** Claude Haiku 5.5 reads each persona's bio and each of the 57 published quest cards **once** and returns
  p(accept), p(save) and an expected rating (cached in `data/processed/sim/judgments.jsonl`). The 20-session runs
  for every policy replay offline from that cache.
- **Validity check (pending):** 50 stratified persona–quest pairs are queued for the author to judge blind, to
  measure how well the simulator agrees with a person.

## D4 · Generator fine-tuning set

Prompt → quest pairs for the LoRA fine-tune (`python -m sidequest_ml.generator.sft_data`):

- **Prompt:** the same layout the generator sees in production. It contains the target place's facts, up to 4
  companion places within 600 m (dense MiniLM retrieval), up to 8 existing nearby quests ("don't repeat these")
  and 2 style examples.
- **Answer:** one quest as JSON.
- **Sources:** the 57 author-published quests, plus Claude Haiku 5.5 drafts for other places that the Sonnet 5.5
  judge scored ≥ 4 with no gimmick or ungrounded claim ("distillation").
- **Augmentation:** training examples are repeated 4× with the "existing quests" list and neighbor order
  shuffled and subsampled.
- **Splits by place:** 90/10 train/val (272 / 7 examples). The **test set** is 30 places that appear in no example
  plus 12 Anywhere categories, 42 prompts with no reference answer, scored by the E6 checks.

## Seed data

`supabase db reset` loads only the catalog (`supabase/seed/10_catalog.sql`). There are no fake users, quests or
notifications: profiles, follows, logs and notifications all come from real sign-ups and activity. The mockup's names
and copy are design references only.

## Limitations

- OSM coverage is uneven: a lot of restaurants, few murals or viewpoints. The manual list and Anywhere quests fill the gaps.
- Duke venue geocoding only covers venues whose names match an OSM feature. Room-level venues are dropped.
- Yelp users aren't Durham students. D2 is a proxy for warm-start ranking quality, not a model of real Sidequest users.
- LLM-drafted quests can carry the drafting model's style biases. Human review and editing reduce this but don't remove it.

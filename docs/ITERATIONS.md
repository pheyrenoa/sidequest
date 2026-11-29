<!-- AI-assisted: Claude Code; reviewed/modified by Phey. -->
# Eval-driven iterations

Each entry: what the evaluation showed, what we changed, and the before/after numbers on the same evaluation.

## 1. Crowd feature in the LinUCB re-ranker (E4, 2026-11-29)

**What E4 showed.** On the Durham catalog (57 published quests, 200 simulated personas, 20 sessions each, Claude
Haiku 5.5 as the simulator), the plain popularity ranking beat our personalized model:

| policy | avg reward / persona | regret vs oracle | accept rate |
|---|---|---|---|
| popularity | 41.5 | 24.7 | 0.094 |
| two-tower alone | 37.5 | 32.9 | 0.087 |
| two-tower + LinUCB (α 0.1, β 0.3) | 40.8 | 27.2 | 0.094 |

**Diagnosis.** The two-tower was trained on Yelp and transfers only weakly to Durham quests. The popularity
policy wins because it learns from everyone: by the time later personas arrive, it already knows which quests people
accept. Our bandit was per-user only, so each persona started from scratch and never saw that crowd signal.

**Change.** Add an 18th context feature, `crowd`: each quest's accept rate over all earlier users, smoothed toward
the global rate (20 pseudo-impressions) and expressed as lift over the average, clipped to [−1, 1]. We also gave new
users a starting weight on it (θ₀ = e_tt + w·e_crowd), so the crowd signal helps before any personal feedback. Code:
`ml/src/sidequest_ml/recsys/bandit.py` (`crowd_score`, `prior_crowd`); simulator in `simulation/simulate.py`.

**Result** (same cached judgments and the same random draws, so the comparison is exact; all at α 0.1, β 0.3):

| policy | avg reward / persona | regret vs oracle | accept rate | categories accepted |
|---|---|---|---|---|
| LinUCB, no crowd (before) | 40.8 | 27.2 | 0.094 | 6.7 |
| + crowd feature, w = 0 | 43.1 | 22.3 | 0.100 | 7.0 |
| **+ crowd feature, w = 0.5** | **44.1** | 18.4 | 0.105 | 7.1 |
| + crowd feature, w = 1 | 43.9 | 18.2 | 0.105 | 7.5 |
| + crowd feature, w = 2 | 43.5 | 18.2 | 0.104 | 7.8 |
| popularity (reference) | 41.5 | 24.7 | 0.094 | 8.0 |

The crowd feature adds **+8% reward over the old LinUCB and +6% over popularity**, and cuts regret by a third. We
ship w = 0.5 (highest reward). Larger w trades a little reward for more category variety.

**Caveats.**
- w was picked on the same simulation it is reported on. Every w beats both baselines, so the conclusion doesn't
  depend on that choice, but the exact 44.1 is slightly optimistic.
- In the simulation, "the crowd" is the personas simulated earlier. In the app it's real users, and at launch there
  are few of them. With no data, `crowd = 0` and the ranking falls back to two-tower + quality.
- Popular quests can get more popular just from being shown more (a rich-get-richer effect). The smoothing, MMR and
  category caps limit this. E8 should check exposure concentration once there's real traffic.
- The simulator's validity check against human judgments (blueprint D3) is still pending.

Raw numbers: `docs/results/e4_simulation.json`; figure: `docs/results/figures/e4_cumulative_reward.png`.

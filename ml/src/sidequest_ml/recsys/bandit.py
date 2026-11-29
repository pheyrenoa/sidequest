# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Contextual re-ranker (APP_BLUEPRINT.md §12.2): per-user LinUCB + quality prior + diversity post-processing.

Context x (d = 18) for a (user, quest) pair:
  [two-tower score, quality q̃, category group one-hot (8), cost, effort, est_minutes norm, distance norm,
   hour sin, hour cos, is_weekend, crowd]
crowd = the quest's smoothed global accept rate, centered on the catalog average (see crowd_score); added in the
E4 follow-up iteration (docs/ITERATIONS.md) because popularity beat two-tower on the Durham catalog.
Score = θᵀx + α·sqrt(xᵀA⁻¹x) + β·q̃, with θ = A⁻¹b per user (Li et al., WWW 2010).
q̃ = (quality_blend − 3) / 2 ∈ [−1, 1], where quality_blend is the judge score blended with ratings (§12.2).
Reward: complete = 1.0 + 0.1·(rating − 3); accept/save = 0.6; dismiss = 0; impression ignored ≥ 3 sessions = 0.
Diversity: MMR (λ = 0.3) on item vectors, at most 2 consecutive quests from the same category group or place,
≤ 3 Anywhere and ≤ 4 AI quests in every window of 10."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..taxonomy import CATEGORIES

D = 18
# 12 categories → 8 groups (keeps the context small enough to learn per user from a few dozen events)
CATEGORY_GROUP = {
    "food_drink": 0, "outdoors_trails": 1, "fitness": 1, "art_murals": 2, "photography": 2, "history": 3,
    "music_nightlife": 4, "thrift_shopping": 5, "books": 5, "games_puzzles": 6, "hidden_gems": 6, "campus_life": 7,
}
assert set(CATEGORY_GROUP) == set(CATEGORIES)
COST = {"free": 0.0, "budget": 0.5, "splurge": 1.0}
EFFORT = {"low": 0.0, "medium": 0.5, "high": 1.0}
REWARD = {"save": 0.6, "accept": 0.6, "dismiss": 0.0, "ignored": 0.0}


@dataclass
class Candidate:
    quest_id: str
    tt_score: float                  # two-tower inner product (cosine, in [−1, 1])
    category: str
    price_tier: str | None = None    # free | budget | splurge (None = unknown)
    effort: str | None = None
    est_minutes: float | None = None
    distance_mi: float | None = None  # None for Anywhere quests
    quality_blend: float | None = None
    anywhere: bool = False
    ai: bool = False
    place_id: str | None = None
    item_vec: np.ndarray | None = None  # for MMR similarity
    crowd: float = 0.0                # crowd_score(...) ∈ [−1, 1]; 0 = average or no data


def quality_tilde(blend: float | None) -> float:
    return 0.0 if blend is None else max(-1.0, min(1.0, (blend - 3.0) / 2.0))


def crowd_score(accepts: float, impressions: float, global_rate: float, m: float = 20.0) -> float:
    """Smoothed accept rate (m pseudo-impressions at the global rate), as relative lift over the global rate,
    clipped to [−1, 1]. A quest with no impressions scores 0."""
    g = max(global_rate, 1e-3)
    rate = (accepts + m * g) / (impressions + m)
    return max(-1.0, min(1.0, (rate - g) / g))


def context(c: Candidate, hour: float, weekend: bool) -> np.ndarray:
    x = np.zeros(D)
    x[0] = c.tt_score
    x[1] = quality_tilde(c.quality_blend)
    x[2 + CATEGORY_GROUP.get(c.category, 6)] = 1.0
    x[10] = COST.get(c.price_tier, 0.5)
    x[11] = EFFORT.get(c.effort, 0.5)
    x[12] = min(1.0, (c.est_minutes or 60.0) / 240.0)
    x[13] = 0.0 if c.distance_mi is None else min(1.0, c.distance_mi / 5.0)  # Anywhere = no travel
    x[14] = math.sin(2 * math.pi * hour / 24)
    x[15] = math.cos(2 * math.pi * hour / 24)
    x[16] = 1.0 if weekend else 0.0
    x[17] = c.crowd
    return x


def reward(event: str, rating: int | None = None) -> float:
    if event == "complete":
        return 1.0 + 0.1 * ((rating or 3) - 3)
    return REWARD[event]


@dataclass
class LinUCB:
    """One user's bandit. A starts as λI so a new user's score is driven by the two-tower and quality terms.
    prior_crowd: starting weight on the crowd feature (θ₀ = e_tt + prior_crowd·e_crowd), so new users also
    benefit from what everyone else accepted; it is learnable like the rest of θ."""
    alpha: float = 0.5
    lam: float = 1.0
    prior_crowd: float = 0.0
    A: np.ndarray = field(default_factory=lambda: np.eye(D))
    b: np.ndarray = field(default_factory=lambda: np.zeros(D))
    n_updates: int = 0

    def __post_init__(self):
        if self.n_updates == 0 and np.allclose(self.A, np.eye(D)):
            self.A = self.lam * np.eye(D)
        # Prior: before any feedback, rank by the two-tower score (θ = e₀). Stored in b so it's learnable.
        if self.n_updates == 0 and not self.b.any():
            theta0 = np.eye(D)[0] + self.prior_crowd * np.eye(D)[17]
            self.b = self.A @ theta0

    def scores(self, X: np.ndarray) -> np.ndarray:
        A_inv = np.linalg.inv(self.A)
        theta = A_inv @ self.b
        explore = np.sqrt(np.einsum("ij,jk,ik->i", X, A_inv, X).clip(min=0))
        return X @ theta + self.alpha * explore

    def update(self, x: np.ndarray, r: float) -> None:
        self.A += np.outer(x, x)
        self.b += r * x
        self.n_updates += 1

    def to_json(self) -> dict:
        """Matches the bandit_state table: a jsonb, b jsonb, n_updates int."""
        return {"a": self.A.tolist(), "b": self.b.tolist(), "n_updates": self.n_updates}

    @classmethod
    def from_json(cls, row: dict, alpha: float = 0.5) -> "LinUCB":
        A, b = np.array(row["a"], dtype=float), np.array(row["b"], dtype=float)
        if A.shape[0] < D:  # state saved with an older, smaller context: pad new features with the prior λ=1
            k = D - A.shape[0]
            A = np.pad(A, ((0, k), (0, k)))
            A[-k:, -k:] = np.eye(k)
            b = np.pad(b, (0, k))
        return cls(alpha=alpha, A=A, b=b, n_updates=int(row["n_updates"]))


def _ok_to_place(chosen: list[Candidate], c: Candidate, max_run: int = 2, max_anywhere: int = 3, max_ai: int = 4) -> bool:
    tail = chosen[-max_run:]
    if len(tail) == max_run and all(CATEGORY_GROUP.get(t.category) == CATEGORY_GROUP.get(c.category) for t in tail):
        return False
    if c.place_id and len(tail) == max_run and all(t.place_id == c.place_id for t in tail):
        return False
    window = chosen[-9:]  # the new item plus the previous 9 form a window of 10
    if c.anywhere and sum(t.anywhere for t in window) >= max_anywhere:
        return False
    if c.ai and sum(t.ai for t in window) >= max_ai:
        return False
    return True


def time_features(X: np.ndarray, hour: float, weekend: bool) -> np.ndarray:
    X[:, 14] = math.sin(2 * math.pi * hour / 24)
    X[:, 15] = math.cos(2 * math.pi * hour / 24)
    X[:, 16] = 1.0 if weekend else 0.0
    return X


def rerank(cands: list[Candidate], bandit: LinUCB, hour: float, weekend: bool, k: int = 10,
           beta: float = 0.3, mmr_lambda: float = 0.3, X: np.ndarray | None = None,
           V: np.ndarray | None = None, caps: bool = True) -> list[tuple[Candidate, np.ndarray, float]]:
    """Returns the top-k (candidate, context, score) after LinUCB + β·q̃ and the diversity rules.

    MMR: repeatedly pick argmax (1−λ)·score_norm − λ·(max cosine to items already picked), skipping
    candidates that would break the run/Anywhere/AI caps. X (contexts) and V (unit item vectors) can be
    passed in precomputed; otherwise they're built from the candidates."""
    n = len(cands)
    if n == 0:
        return []
    X = np.stack([context(c, hour, weekend) for c in cands]) if X is None else time_features(X.copy(), hour, weekend)
    if V is None and all(c.item_vec is not None for c in cands):
        V = np.stack([c.item_vec for c in cands])
        V = V / (np.linalg.norm(V, axis=1, keepdims=True) + 1e-9)
    s = bandit.scores(X) + beta * X[:, 1]
    s_norm = (s - s.min()) / (s.max() - s.min() + 1e-9)
    max_sim = np.zeros(n)
    available = np.ones(n, dtype=bool)
    chosen: list[int] = []
    for _ in range(min(k, n)):
        vals = (1 - mmr_lambda) * s_norm - mmr_lambda * max_sim
        vals[~available] = -np.inf
        order = np.argsort(-vals)
        pick = None
        for j in order:
            if not available[j]:
                break
            if not caps or _ok_to_place([cands[i] for i in chosen], cands[j]):
                pick = int(j)
                break
        if pick is None:  # caps can't be met with what's left: take the best remaining
            pick = int(order[0])
        chosen.append(pick)
        available[pick] = False
        if V is not None:
            max_sim = np.maximum(max_sim, V @ V[pick])
    return [(cands[i], X[i], float(s[i])) for i in chosen]

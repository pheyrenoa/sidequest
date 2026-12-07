# AI-assisted: Claude Code; reviewed/modified by Phey.
"""D3 simulated personas (APP_BLUEPRINT.md §12.1): 190 from Yelp user clusters × attribute variation + 10 hand-written.

Clusters: k-means (k = 38) on warm Yelp users' taste vectors [category distribution (12) ‖ price distribution (4)].
Each centroid gives interests (categories above its average share) and a price lean; 5 deterministic variations of
time / price / group / mobility make 5 personas per cluster. Bios are templated (no LLM), so personas are reproducible."""
from __future__ import annotations

import json
from itertools import product

import numpy as np

from ..config import PROCESSED_DIR
from ..taxonomy import CATEGORIES
from ..recsys.data import RecData, aggregate_history

CATS = list(CATEGORIES)
OUT = PROCESSED_DIR / "sim" / "personas.json"
TIMES = ["lt1h", "h1_2", "h2_4", "halfday"]
PRICES = ["free", "budget", "splurge"]
GROUPS = ["solo", "friends", "either"]
MOBILITY = ["walk", "bike", "bus", "car"]
TIME_TEXT = {"lt1h": "under an hour", "h1_2": "1–2 hours", "h2_4": "2–4 hours", "halfday": "half a day"}

HANDWRITTEN = [
    dict(name="First-year who just moved in", interests=["campus_life", "food_drink", "hidden_gems"], time_pref="h1_2", price_pref="free", group_pref="friends", mobility="walk",
         bio="Just arrived in Durham, no car, wants to meet people and learn the city without spending much."),
    dict(name="Grad student on a budget", interests=["books", "outdoors_trails", "food_drink"], time_pref="lt1h", price_pref="free", group_pref="solo", mobility="bike",
         bio="Busy PhD student who wants short breaks outside the lab; cheap or free only."),
    dict(name="Art-curious sophomore", interests=["art_murals", "photography", "thrift_shopping"], time_pref="h1_2", price_pref="budget", group_pref="either", mobility="walk",
         bio="Loves murals, galleries and thrifting; always looking for something to photograph."),
    dict(name="Fitness-focused junior", interests=["fitness", "outdoors_trails"], time_pref="h1_2", price_pref="free", group_pref="friends", mobility="bike",
         bio="Runs and bikes most days; likes active plans with friends, not sitting around."),
    dict(name="Foodie with a car", interests=["food_drink", "hidden_gems"], time_pref="h2_4", price_pref="splurge", group_pref="friends", mobility="car",
         bio="Will drive across town for a great meal or a hole-in-the-wall dessert spot."),
    dict(name="Quiet introvert", interests=["books", "history", "art_murals"], time_pref="h1_2", price_pref="free", group_pref="solo", mobility="walk",
         bio="Prefers calm solo outings: bookshops, museums, a bench with a view."),
    dict(name="Music and nightlife fan", interests=["music_nightlife", "food_drink"], time_pref="h2_4", price_pref="budget", group_pref="friends", mobility="bus",
         bio="Goes to shows and open mics; likes evening plans with a group."),
    dict(name="History buff", interests=["history", "photography", "hidden_gems"], time_pref="h2_4", price_pref="free", group_pref="solo", mobility="car",
         bio="Reads every plaque; interested in Durham's tobacco and civil-rights history."),
    dict(name="Game-night organizer", interests=["games_puzzles", "food_drink", "campus_life"], time_pref="h1_2", price_pref="budget", group_pref="friends", mobility="walk",
         bio="Always planning something for the friend group: puzzles, games, cheap eats."),
    dict(name="Weekend explorer", interests=["outdoors_trails", "photography", "hidden_gems", "history"], time_pref="halfday", price_pref="budget", group_pref="either", mobility="car",
         bio="Saves weekends for long outings: trails, river parks, small-town finds."),
]


def kmeans(X: np.ndarray, k: int, iters: int = 50, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    C = X[rng.choice(len(X), k, replace=False)]
    for _ in range(iters):
        lab = ((X[:, None, :] - C[None]) ** 2).sum(-1).argmin(1)
        newC = np.stack([X[lab == j].mean(0) if (lab == j).any() else C[j] for j in range(k)])
        if np.allclose(newC, C):
            break
        C = newC
    return C, lab


def _bio(p: dict) -> str:
    likes = ", ".join(CATEGORIES[c].lower() for c in p["interests"])
    group = {"solo": "usually goes alone", "friends": "usually goes with friends", "either": "goes alone or with friends"}[p["group_pref"]]
    price = {"free": "wants free things", "budget": "keeps it under about $20", "splurge": "will pay for something special"}[p["price_pref"]]
    return f"Into {likes}. Has {TIME_TEXT[p['time_pref']]} for a typical outing, {price}, {group}, gets around by {p['mobility']}."


def build(data: RecData, k: int = 38, per_cluster: int = 5, seed: int = 0) -> list[dict]:
    import torch
    tu, ti = torch.from_numpy(data.train_u), torch.from_numpy(data.train_i)
    sums = aggregate_history(data, tu.to(data.text_emb.device), ti.to(data.text_emb.device), data.n_users)
    n = sums["n"].cpu().numpy()
    keep = n >= 5
    cat = (sums["cat"].cpu().numpy() / np.maximum(n, 1)[:, None])[keep]
    price = sums["price"].cpu().numpy()[keep]
    price = price / np.maximum(price.sum(1, keepdims=True), 1)
    C, lab = kmeans(np.hstack([cat, price]), k, seed=seed)
    variations = list(product(TIMES, GROUPS, MOBILITY))
    rng = np.random.default_rng(seed)
    personas = []
    for j, c in enumerate(C):
        share = c[:12]
        interests = [CATS[i] for i in np.argsort(-share) if share[i] > 1 / 12][:4] or [CATS[int(share.argmax())]]
        lean = PRICES[min(2, int(round(float(c[12:] @ np.arange(4)))))]  # Yelp $–$$$$ → free/budget/splurge lean
        for v in rng.choice(len(variations), per_cluster, replace=False):
            t, g, m = variations[v]
            price_pref = lean if rng.random() < 0.6 else PRICES[int(rng.integers(3))]
            p = dict(id=f"y{j:02d}-{len(personas) % per_cluster}", source="yelp_cluster", cluster=j,
                     cluster_size=int((lab == j).sum()), interests=interests, time_pref=t, price_pref=price_pref,
                     group_pref=g, mobility=m)
            p["bio"] = _bio(p)
            personas.append(p)
    for i, h in enumerate(HANDWRITTEN):
        personas.append(dict(id=f"h{i:02d}", source="handwritten", **h))
    return personas


def load_or_build(data: RecData | None = None) -> list[dict]:
    if OUT.exists():
        return json.loads(OUT.read_text())
    from ..recsys.data import load_yelp
    personas = build(data or load_yelp())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(personas, indent=2))
    return personas

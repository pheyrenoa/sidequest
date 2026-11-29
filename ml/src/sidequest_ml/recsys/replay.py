# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Offline replay of two-tower vs two-tower + LinUCB on the Yelp test users (E1 row; α sweep for E4 tuning).

Protocol (an approximation of Li et al. 2010's replay: Yelp logs only positives, not what users were shown):
- Candidates: the trained two-tower's top 200 items for the user (history from train+val masked out).
- Steps: walk the user's test items in time order. At each step a policy shows 10 candidates; it's a hit if
  the true next item is among them. Context hour/weekend come from that interaction's timestamp.
- LinUCB updates on what it showed: reward 1 for the true item if shown, 0 for the other shown items
  ("impression ignored"). The true item is then removed from the candidates (already consumed).
- Two-tower alone shows its static top 10 at each step (same candidates, no learning).
Yelp items have no effort/minutes/distance (constant in the context); q̃ comes from Yelp stars blended with
review counts the same way quality_blend blends judge score and ratings.

    python -m sidequest_ml.recsys.replay --users 3000"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd
import torch

from ..taxonomy import CATEGORIES
from .bandit import Candidate, LinUCB, context, rerank
from .data import YELP_DIR, load_yelp, to_device
from .experiments import _write
from .train import ARTIFACTS, Config, device, two_tower_scorer
from .two_tower import TwoTower

CATS = list(CATEGORIES)


def yelp_quality(stars: np.ndarray, counts: np.ndarray) -> np.ndarray:
    return (3 * 3.5 + counts * stars) / (3 + counts)


def yelp_price_tier(p: float) -> str | None:
    if pd.isna(p):
        return None
    return "budget" if p <= 2 else "splurge"


def load_model(data) -> TwoTower:
    ckpt = torch.load(ARTIFACTS / "two_tower.pt", map_location=data.text_emb.device)
    cfg = Config(**ckpt["config"])
    model = TwoTower(cfg.dim, cfg.dropout, cfg.use_item_text).to(data.text_emb.device)
    model.load_state_dict(ckpt["state_dict"])
    return model.eval()


def run(n_users: int = 3000, alphas=(0.0, 0.1, 0.5, 1.0), betas=(0.0, 0.3), seed: int = 0) -> dict:
    data = to_device(load_yelp(), device())
    model = load_model(data)
    items = pd.read_parquet(YELP_DIR / "items.parquet")
    inter = pd.read_parquet(YELP_DIR / "interactions.parquet")
    test_ts = inter[inter["split"] == "test"].set_index(["user_id", "item_id"])["ts"]
    users_by_index = sorted(inter["user_id"].unique())
    quality = yelp_quality(items["stars"].to_numpy(), items["review_count"].to_numpy())
    tiers = [yelp_price_tier(p) for p in items["price"]]

    split = data.splits["test"]
    rng = np.random.default_rng(seed)
    rows = np.sort(rng.choice(len(split), min(n_users, len(split)), replace=False))
    score_fn = two_tower_scorer(model, data, split)
    item_vecs = model.all_item_vectors(data.n_items, data.item_feats, data.text_emb).cpu().numpy()

    policies = {"two_tower": None} | {f"linucb_a{a}_b{b}": (a, b) for a in alphas for b in betas}
    hits = {p: 0 for p in policies}
    steps = 0
    for start in range(0, len(rows), 512):
        chunk = rows[start:start + 512]
        scores = score_fn(chunk).float()
        for r_local, r in enumerate(chunk):
            h = split.hist_idx[split.hist_ptr[r]:split.hist_ptr[r + 1]]
            scores[r_local, torch.from_numpy(h).to(scores.device)] = float("-inf")
        top = torch.topk(scores, 200, dim=1)
        top_idx, top_val = top.indices.cpu().numpy(), top.values.cpu().numpy()
        for r_local, r in enumerate(chunk):
            uid = users_by_index[split.users[r]]
            targets = list(split.targets(r))
            times = [test_ts.get((uid, data.item_ids[t])) for t in targets]
            order = np.argsort([t.value if t is not None else 0 for t in times])
            base = [Candidate(quest_id=str(i), tt_score=float(v), category=CATS[int(data.item_feats["cat"][i])]
                              if int(data.item_feats["cat"][i]) < 12 else "hidden_gems",
                              price_tier=tiers[i], quality_blend=float(quality[i]), item_vec=item_vecs[i])
                    for i, v in zip(top_idx[r_local], top_val[r_local])]
            Xb = np.stack([context(c, 12.0, False) for c in base])
            Vb = item_vecs[top_idx[r_local]]
            Vb = Vb / (np.linalg.norm(Vb, axis=1, keepdims=True) + 1e-9)
            ids = np.array([int(c.quest_id) for c in base])
            bandits = {p: LinUCB(alpha=ab[0]) for p, ab in policies.items() if ab}
            pools = {p: np.ones(len(base), dtype=bool) for p in policies}
            for o in order:
                target, ts = int(targets[o]), times[o]
                hour = ts.hour + ts.minute / 60 if ts is not None else 12.0
                weekend = bool(ts is not None and ts.dayofweek >= 5)
                steps += 1
                for p, ab in policies.items():
                    live = np.flatnonzero(pools[p])
                    if ab is None:  # static two-tower top 10 (candidates are already in score order)
                        hits[p] += target in ids[live[:10]]
                    else:
                        picked = rerank([base[j] for j in live], bandits[p], hour, weekend, k=10, beta=ab[1],
                                        X=Xb[live], V=Vb[live])
                        hit = False
                        for c, x, _ in picked:
                            is_hit = int(c.quest_id) == target
                            hit |= is_hit
                            bandits[p].update(x, 1.0 if is_hit else 0.0)
                        hits[p] += hit
                    pools[p] &= ids != target
    results = {p: {"hit_rate@10": hits[p] / max(steps, 1)} for p in policies}
    return {"users": len(rows), "steps": steps, "results": results}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--users", type=int, default=3000)
    args = ap.parse_args()
    out = run(args.users)
    for p, m in sorted(out["results"].items(), key=lambda kv: -kv[1]["hit_rate@10"]):
        print(f"{p:22s} hit_rate@10={m['hit_rate@10']:.4f}")
    _write("e1_replay.json", {"protocol": "offline replay, see sidequest_ml/recsys/replay.py", **out})


if __name__ == "__main__":
    main()

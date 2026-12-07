# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Ranking metrics and a shared evaluator, so every model (baselines and two-tower) is scored the same way.

Per user: rank all items except the user's history, compare the top-K with the held-out targets.
- Recall@K  = |top-K ∩ targets| / |targets|
- NDCG@K    = DCG of hits in top-K / ideal DCG with min(|targets|, K) hits (binary relevance)
- MRR@100   = 1 / rank of the first target within the top 100 (0 if none)
- Coverage@10 = distinct items appearing in anyone's top-10 / catalog size
- Novelty@10  = mean self-information −log2(pop_i / Σpop) of recommended items (higher = less popular)"""
from __future__ import annotations

from typing import Callable

import numpy as np
import torch

from .data import Split

KS = (10, 20)
TOP = 100


def ranking_metrics(top: np.ndarray, targets: list[np.ndarray]) -> dict[str, float]:
    """top: (n_users, ≥100) item indices in rank order; targets: per-user arrays of relevant items."""
    rec = {k: [] for k in KS}
    ndcg, mrr = [], []
    discounts = 1.0 / np.log2(np.arange(2, TOP + 2))
    for row, tgt in zip(top, targets):
        if len(tgt) == 0:
            continue
        hit = np.isin(row[:TOP], tgt)
        for k in KS:
            rec[k].append(hit[:k].sum() / len(tgt))
        dcg = (hit[:10] * discounts[:10]).sum()
        idcg = discounts[:min(len(tgt), 10)].sum()
        ndcg.append(dcg / idcg)
        first = np.flatnonzero(hit)
        mrr.append(1.0 / (first[0] + 1) if len(first) else 0.0)
    out = {f"recall@{k}": float(np.mean(v)) for k, v in rec.items()}
    out["ndcg@10"] = float(np.mean(ndcg))
    out["mrr@100"] = float(np.mean(mrr))
    out["users"] = len(ndcg)
    return out


def evaluate(score_fn: Callable[[np.ndarray], torch.Tensor], split: Split, n_items: int, pop: np.ndarray,
             chunk: int = 2048, max_users: int | None = None, seed: int = 0, return_top: bool = False):
    """score_fn(split_row_indices) → (len(rows), n_items) scores. History items are masked out."""
    rows_all = np.arange(len(split))
    if max_users and len(rows_all) > max_users:  # fast validation during training
        rows_all = np.sort(np.random.default_rng(seed).choice(rows_all, max_users, replace=False))
    tops, targets = [], []
    for start in range(0, len(rows_all), chunk):
        rows = rows_all[start:start + chunk]
        scores = score_fn(rows).float()
        lengths = split.hist_ptr[rows + 1] - split.hist_ptr[rows]
        if lengths.sum():  # mask every history item of the chunk in one indexed write
            r_local = np.repeat(np.arange(len(rows)), lengths)
            h = np.concatenate([split.hist_idx[split.hist_ptr[r]:split.hist_ptr[r + 1]] for r in rows])
            scores[torch.from_numpy(r_local).to(scores.device), torch.from_numpy(h).to(scores.device)] = float("-inf")
        k = min(TOP, n_items - int(lengths.max()) if len(lengths) else TOP)  # never reach masked items
        tops.append(torch.topk(scores, k, dim=1).indices.cpu().numpy())
        targets += [split.targets(r) for r in rows]
    width = min(t.shape[1] for t in tops)
    top = np.concatenate([t[:, :width] for t in tops])
    m = ranking_metrics(top, targets)
    top10 = top[:, :10]
    m["coverage@10"] = float(len(np.unique(top10)) / n_items)
    p = (pop + 1) / (pop + 1).sum()
    m["novelty@10"] = float(np.mean(-np.log2(p[top10])))
    return (m, top, rows_all) if return_top else m

# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Baselines for E1: Random, Popularity, Content-only (APP_BLUEPRINT.md §12.2)."""
from __future__ import annotations

import numpy as np
import torch

from .data import RecData, Split, aggregate_history, split_history_tensors


def random_scorer(data: RecData, seed: int = 0):
    g = torch.Generator().manual_seed(seed)

    def score(rows: np.ndarray) -> torch.Tensor:
        return torch.rand(len(rows), data.n_items, generator=g)
    return score


def popularity_scorer(data: RecData):
    pop = torch.from_numpy(np.log1p(data.pop)).float()

    def score(rows: np.ndarray) -> torch.Tensor:
        return pop.unsqueeze(0).expand(len(rows), -1).clone()
    return score


def content_scorer(data: RecData, split: Split):
    """Cosine between the mean text embedding of the user's history and each item's text embedding."""
    dev = data.text_emb.device
    rows, items = split_history_tensors(split, dev)
    sums = aggregate_history(data, rows, items, len(split))
    user_text = torch.nn.functional.normalize(sums["text"], dim=1)
    item_text = torch.nn.functional.normalize(data.text_emb, dim=1)

    def score(r: np.ndarray) -> torch.Tensor:
        return user_text[torch.from_numpy(r).to(dev)] @ item_text.T
    return score

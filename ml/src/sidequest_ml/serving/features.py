# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Torch-free serving pieces of the two-tower model (APP_BLUEPRINT.md §12.2 "Serving").

The API runs the towers in numpy from weights exported by `serving.export` (towers.npz), so the Render image
needs no torch. Features follow exactly what E4 used on the Durham catalog (simulation/simulate.py):
- item: MiniLM text of "title. hook steps…", category, cost; setting/group/minutes/effort = "unknown" (Yelp never
  had them, so the trained embeddings for real values are untrained noise).
- user static (28): interest distribution (12) · budget one-hot (4) · mobility/group/time zeros (12, unknown on
  Yelp); plus mean MiniLM text and mean item vector of the user's history (zeros when empty)."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from ..taxonomy import CATEGORIES

CATS = list(CATEGORIES)
COST_INDEX = {"free": 0, "budget": 1, "splurge": 2}
STATIC_DIM = 28
TEXT_DIM = 384


def quest_text(q: dict) -> str:
    """The text that gets embedded for a quest (MiniLM, no prefix). Same as E4."""
    return f"{q['title']}. {q['hook']} " + " ".join(q.get("steps") or [])


def user_static(interests: list[str], price_pref: str | None) -> np.ndarray:
    x = np.zeros(STATIC_DIM, dtype=np.float32)
    known = [c for c in interests if c in CATEGORIES]
    for c in known:
        x[CATS.index(c)] = 1.0 / len(known)
    if price_pref in COST_INDEX:
        x[12 + COST_INDEX[price_pref]] = 1.0
    return x


def _gelu(x: np.ndarray) -> np.ndarray:
    # exact (erf) GELU, as torch.nn.GELU() default
    return 0.5 * x * (1.0 + np.vectorize(math.erf)(x / math.sqrt(2.0)))


def _layernorm(x: np.ndarray, w: np.ndarray, b: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mu = x.mean(-1, keepdims=True)
    var = x.var(-1, keepdims=True)
    return (x - mu) / np.sqrt(var + eps) * w + b


def _normalize(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


class Towers:
    """Both towers in numpy. Weights: towers.npz written by `python -m sidequest_ml.serving.export`."""

    def __init__(self, path: Path):
        w = np.load(path)
        self.w = {k: w[k].astype(np.float32) for k in w.files}
        self.dim = int(self.w["item.4.weight"].shape[0])
        self.unknown = {k: self.w[f"emb.{k}"].shape[0] - 1 for k in ("setting", "group", "minutes", "effort")}

    def _mlp(self, prefix: str, x: np.ndarray) -> np.ndarray:
        w = self.w
        h = x @ w[f"{prefix}.0.weight"].T + w[f"{prefix}.0.bias"]
        h = _gelu(_layernorm(h, w[f"{prefix}.1.weight"], w[f"{prefix}.1.bias"]))
        return _normalize(h @ w[f"{prefix}.4.weight"].T + w[f"{prefix}.4.bias"])

    def item_vector(self, text_emb: np.ndarray, category: str, price_tier: str) -> np.ndarray:
        e = self.w
        parts = [np.asarray(text_emb, dtype=np.float32),
                 e["emb.cat"][CATS.index(category) if category in CATEGORIES else len(CATS)],
                 e["emb.cost"][COST_INDEX.get(price_tier, e["emb.cost"].shape[0] - 1)]]
        parts += [e[f"emb.{k}"][self.unknown[k]] for k in ("setting", "group", "minutes", "effort")]
        return self._mlp("item", np.concatenate(parts)[None, :])[0]

    def user_vector(self, static: np.ndarray, hist_text: np.ndarray | None, hist_item: np.ndarray | None) -> np.ndarray:
        """hist_text: (n, 384) MiniLM embeddings of history quests; hist_item: (n, dim) their item vectors."""
        text = np.zeros(TEXT_DIM, np.float32) if hist_text is None or len(hist_text) == 0 else hist_text.mean(0)
        iv = np.zeros(self.dim, np.float32) if hist_item is None or len(hist_item) == 0 else hist_item.mean(0)
        return self._mlp("user", np.concatenate([static, text, iv]).astype(np.float32)[None, :])[0]

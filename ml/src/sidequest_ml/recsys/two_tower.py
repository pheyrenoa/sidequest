# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Two-tower retrieval model (APP_BLUEPRINT.md §12.2), custom PyTorch.

Item tower: [text_emb(384, frozen) ‖ category(13→16) ‖ cost(5→4) ‖ setting(4→4) ‖ group(5→4) ‖
             minutes(7→4) ‖ effort(4→4)] → Linear(·,256) → LayerNorm → GELU → Dropout → Linear(256,d) → L2
User tower: [static 28 ‖ mean history text(384) ‖ mean history item vector(d, stop-grad)]
             → Linear(·,256) → LayerNorm → GELU → Dropout → Linear(256,d) → L2
(Each embedding vocab has one extra "unknown" index; Yelp items are unknown on setting/group/minutes/effort.)

Losses:
- in-batch sampled softmax with temperature τ and logQ popularity correction (Yi et al., RecSys 2019):
  logits_ij = u_i·v_j / τ − log q_j, label = diagonal; duplicate items in the batch are masked out.
- BPR with one uniformly sampled negative (ablation)."""
from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn

from .data import USER_STATIC_DIM, VOCAB

EMB_DIMS = {"cat": 16, "cost": 4, "setting": 4, "group": 4, "minutes": 4, "effort": 4}
TEXT_DIM = 384


def _mlp(d_in: int, d_out: int, dropout: float) -> nn.Sequential:
    return nn.Sequential(nn.Linear(d_in, 256), nn.LayerNorm(256), nn.GELU(), nn.Dropout(dropout), nn.Linear(256, d_out))


class TwoTower(nn.Module):
    def __init__(self, dim: int = 64, dropout: float = 0.2, use_item_text: bool = True):
        super().__init__()
        self.dim, self.use_item_text = dim, use_item_text
        self.embs = nn.ModuleDict({k: nn.Embedding(VOCAB[k], d) for k, d in EMB_DIMS.items()})
        item_in = sum(EMB_DIMS.values()) + (TEXT_DIM if use_item_text else 0)
        self.item_mlp = _mlp(item_in, dim, dropout)
        self.user_mlp = _mlp(USER_STATIC_DIM + TEXT_DIM + dim, dim, dropout)

    def item_vectors(self, item_ids: torch.Tensor, item_feats: dict[str, torch.Tensor], text_emb: torch.Tensor) -> torch.Tensor:
        parts = [self.embs[k](item_feats[k][item_ids]) for k in EMB_DIMS]
        if self.use_item_text:
            parts.insert(0, text_emb[item_ids])
        return F.normalize(self.item_mlp(torch.cat(parts, dim=1)), dim=1)

    def user_vectors(self, static: torch.Tensor, text_mean: torch.Tensor, iv_mean: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.user_mlp(torch.cat([static, text_mean, iv_mean.detach()], dim=1)), dim=1)

    @torch.no_grad()
    def all_item_vectors(self, n_items: int, item_feats, text_emb, batch: int = 8192) -> torch.Tensor:
        was = self.training
        self.eval()
        dev = text_emb.device
        out = torch.cat([self.item_vectors(torch.arange(s, min(s + batch, n_items), device=dev), item_feats, text_emb)
                         for s in range(0, n_items, batch)])
        self.train(was)
        return out


def softmax_loss(u: torch.Tensor, v: torch.Tensor, item_ids: torch.Tensor, tau: float,
                 log_q: torch.Tensor | None) -> torch.Tensor:
    logits = (u @ v.T) / tau
    if log_q is not None:
        logits = logits - log_q[item_ids].unsqueeze(0)
    same = item_ids.unsqueeze(0) == item_ids.unsqueeze(1)
    same.fill_diagonal_(False)  # another row with the same item is not a negative
    logits = logits.masked_fill(same, float("-inf"))
    return F.cross_entropy(logits, torch.arange(len(u), device=u.device))


def bpr_loss(u: torch.Tensor, v_pos: torch.Tensor, v_neg: torch.Tensor, tau: float) -> torch.Tensor:
    return -F.logsigmoid(((u * v_pos).sum(1) - (u * v_neg).sum(1)) / tau).mean()

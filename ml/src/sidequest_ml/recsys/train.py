# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Train the two-tower model (APP_BLUEPRINT.md §12.2).

AdamW (wd 1e-4), cosine LR schedule with 5% warm-up, batch 1024, gradient clipping at 1.0, early stopping on
validation Recall@20 (patience 3). No target leakage: a training example (u, i) builds u's features from u's
other training items (leave-one-out), and the "mean history item vector" uses a stop-grad cache of item
vectors refreshed every epoch.

    python -m sidequest_ml.recsys.train                 # default config, saves ml/artifacts/two_tower.pt
    python -m sidequest_ml.recsys.train --dim 128 --tau 0.05"""
from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch

from ..config import REPO_ROOT
from .data import RecData, Split, aggregate_history, load_yelp, split_history_tensors, to_device, user_features
from .metrics import evaluate
from .two_tower import TwoTower, bpr_loss, softmax_loss

ARTIFACTS = REPO_ROOT / "ml" / "artifacts"


@dataclass
class Config:
    dim: int = 64
    tau: float = 0.1
    dropout: float = 0.2
    lr: float = 1e-3
    weight_decay: float = 1e-4
    batch_size: int = 1024
    max_epochs: int = 30
    patience: int = 3
    warmup_frac: float = 0.05
    loss: str = "softmax"          # softmax | bpr
    logq: bool = True
    use_item_text: bool = True
    optimizer: str = "adamw"       # adamw | adam | sgd
    val_users: int | None = 8000   # subsample validation users per epoch for speed (None = all)
    seed: int = 0


def device() -> torch.device:
    return torch.device("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")


def make_optimizer(model: torch.nn.Module, cfg: Config) -> torch.optim.Optimizer:
    if cfg.optimizer == "adamw":
        return torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    if cfg.optimizer == "adam":
        return torch.optim.Adam(model.parameters(), lr=cfg.lr)
    if cfg.optimizer == "sgd":
        return torch.optim.SGD(model.parameters(), lr=cfg.lr, momentum=0.9, weight_decay=cfg.weight_decay)
    raise ValueError(cfg.optimizer)


def two_tower_scorer(model: TwoTower, data: RecData, split: Split):
    """Score function for metrics.evaluate: user features from the split's history, dot with all items."""
    dev = data.text_emb.device
    model.eval()
    with torch.no_grad():
        item_vecs = model.all_item_vectors(data.n_items, data.item_feats, data.text_emb)
        rows, items = split_history_tensors(split, dev)
        static, text, iv = user_features(aggregate_history(data, rows, items, len(split), item_vecs))

    def score(r: np.ndarray) -> torch.Tensor:
        idx = torch.from_numpy(r).to(dev)
        with torch.no_grad():
            return model.user_vectors(static[idx], text[idx], iv[idx]) @ item_vecs.T
    return score


def train(cfg: Config, data: RecData, log: bool = True) -> tuple[TwoTower, list[dict], dict]:
    torch.manual_seed(cfg.seed)
    rng = np.random.default_rng(cfg.seed)
    dev = data.text_emb.device
    model = TwoTower(cfg.dim, cfg.dropout, cfg.use_item_text).to(dev)
    opt = make_optimizer(model, cfg)

    tu = torch.from_numpy(data.train_u).to(dev)
    ti = torch.from_numpy(data.train_i).to(dev)
    base = aggregate_history(data, tu, ti, data.n_users)  # per-user sums over all training items
    q = torch.from_numpy(data.pop).float().to(dev)
    log_q = torch.log(q.clamp(min=1) / q.sum()) if cfg.logq else None

    n = len(data.train_u)
    steps_per_epoch = math.ceil(n / cfg.batch_size)
    total = steps_per_epoch * cfg.max_epochs
    warm = max(1, int(cfg.warmup_frac * total))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, total - warm))))

    history, best, best_state, bad = [], -1.0, None, 0
    for epoch in range(cfg.max_epochs):
        t0 = time.time()
        cache = model.all_item_vectors(data.n_items, data.item_feats, data.text_emb)  # stop-grad item vectors
        iv_sum = torch.zeros(data.n_users, cfg.dim, device=dev).index_add_(0, tu, cache[ti])
        model.train()
        perm = torch.from_numpy(rng.permutation(n)).to(dev)
        losses = []
        for s in range(0, n, cfg.batch_size):
            b = perm[s:s + cfg.batch_size]
            u, i = tu[b], ti[b]
            # leave-one-out: remove the target item from the user's history sums
            sums = {"n": base["n"][u] - 1, "cat": base["cat"][u] - data.cat_onehot[i],
                    "price": base["price"][u] - data.price_onehot[i],
                    "text": base["text"][u] - data.text_emb[i], "iv": iv_sum[u] - cache[i]}
            static, text, iv = user_features(sums)
            uv = model.user_vectors(static, text, iv)
            pv = model.item_vectors(i, data.item_feats, data.text_emb)
            if cfg.loss == "softmax":
                loss = softmax_loss(uv, pv, i, cfg.tau, log_q)
            else:
                neg = torch.randint(0, data.n_items, (len(b),), device=dev)
                loss = bpr_loss(uv, pv, model.item_vectors(neg, data.item_feats, data.text_emb), cfg.tau)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            losses.append(loss.item())
        val = evaluate(two_tower_scorer(model, data, data.splits["val"]), data.splits["val"], data.n_items, data.pop,
                       max_users=cfg.val_users, seed=cfg.seed)
        rec = {"epoch": epoch + 1, "train_loss": float(np.mean(losses)), "val_recall@20": val["recall@20"],
               "val_ndcg@10": val["ndcg@10"], "lr": sched.get_last_lr()[0], "seconds": round(time.time() - t0, 1)}
        history.append(rec)
        if log:
            print(json.dumps(rec))
        if val["recall@20"] > best:
            best, bad = val["recall@20"], 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= cfg.patience:
                break
    model.load_state_dict(best_state)
    return model, history, {"best_val_recall@20": best, "epochs_run": len(history)}


def save(model: TwoTower, cfg: Config, history: list[dict], path: Path = ARTIFACTS / "two_tower.pt") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": model.state_dict(), "config": asdict(cfg)}, path)
    path.with_suffix(".history.json").write_text(json.dumps(history, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    def as_bool(s: str) -> bool:
        return s.lower() in ("1", "true", "yes")
    for f, v in asdict(Config()).items():
        kind = as_bool if isinstance(v, bool) else type(v) if v is not None else int
        ap.add_argument(f"--{f.replace('_', '-')}", type=kind, default=v)
    args = ap.parse_args()
    cfg = Config(**{k: getattr(args, k) for k in asdict(Config())})
    data = to_device(load_yelp(), device())
    model, history, summary = train(cfg, data)
    save(model, cfg, history)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

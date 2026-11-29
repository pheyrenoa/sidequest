# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Recommender experiments on the Yelp proxy (APP_BLUEPRINT.md §12.6). Results go to docs/results/.

    python -m sidequest_ml.recsys.experiments e3    # tuning grid + optimizer comparison (validation set)
    python -m sidequest_ml.recsys.experiments e1    # baselines vs two-tower, warm test + cold-start (test sets)
    python -m sidequest_ml.recsys.experiments e2    # ablation: item text on/off × softmax/BPR (test set)
    python -m sidequest_ml.recsys.experiments all   # e3 → e1 → e2

Model selection uses validation only; the test sets are read once, by e1/e2, with the config e3 picked.
E1's "two-tower + LinUCB (offline replay)" row is added with the bandit (Phase 2b)."""
from __future__ import annotations

import argparse
import itertools
import json
import platform
import time
from dataclasses import asdict, replace

import numpy as np
import torch

from ..config import REPO_ROOT
from .baselines import content_scorer, popularity_scorer, random_scorer
from .data import load_yelp, to_device
from .metrics import evaluate
from .train import Config, device, save, train, two_tower_scorer

RESULTS = REPO_ROOT / "docs" / "results"
FIGURES = RESULTS / "figures"


def _write(name: str, payload: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    payload = {"generated": time.strftime("%Y-%m-%d %H:%M"), "device": str(device()),
               "machine": platform.machine(), **payload}
    (RESULTS / name).write_text(json.dumps(payload, indent=2))
    print(f"wrote {RESULTS / name}")


def _best_config() -> Config:
    path = RESULTS / "e3_tuning.json"
    if path.exists():
        return Config(**json.loads(path.read_text())["best_config"])
    print("no e3_tuning.json yet; using the default config")
    return Config()


def _full_val(model, data) -> dict:
    return evaluate(two_tower_scorer(model, data, data.splits["val"]), data.splits["val"], data.n_items, data.pop)


def run_e3(data) -> None:
    grid = []
    for dim, tau, dropout in itertools.product((32, 64, 128), (0.05, 0.1), (0.1, 0.3)):
        cfg = Config(dim=dim, tau=tau, dropout=dropout)
        model, hist, summ = train(cfg, data, log=False)
        val = _full_val(model, data)
        grid.append({"config": {"dim": dim, "tau": tau, "dropout": dropout}, "val": val, "epochs": summ["epochs_run"]})
        print(f"dim={dim} tau={tau} dropout={dropout}: val recall@20={val['recall@20']:.4f} ndcg@10={val['ndcg@10']:.4f}")
    best = max(grid, key=lambda g: g["val"]["recall@20"])
    best_cfg = replace(Config(), **best["config"])
    optim = []
    for name, lr in (("adamw", 1e-3), ("adam", 1e-3), ("sgd", 0.05)):
        cfg = replace(best_cfg, optimizer=name, lr=lr)
        model, hist, summ = train(cfg, data, log=False)
        val = _full_val(model, data)
        optim.append({"optimizer": name, "lr": lr, "val": val, "epochs": summ["epochs_run"], "curve": hist})
        print(f"optimizer={name}: val recall@20={val['recall@20']:.4f}")
    best_opt = max(optim, key=lambda o: o["val"]["recall@20"])
    best_cfg = replace(best_cfg, optimizer=best_opt["optimizer"], lr=best_opt["lr"])
    _write("e3_tuning.json", {"split": "val", "grid": grid, "optimizers": optim, "best_config": asdict(best_cfg)})


def plot_curves(history: list[dict], path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ep = [h["epoch"] for h in history]
    fig, ax1 = plt.subplots(figsize=(6, 3.6))
    ax1.plot(ep, [h["train_loss"] for h in history], color="#4E387E", marker="o", label="train loss")
    ax1.set_xlabel("epoch")
    ax1.set_ylabel("train loss", color="#4E387E")
    ax2 = ax1.twinx()
    ax2.plot(ep, [h["val_recall@20"] for h in history], color="#C99A06", marker="s", label="val Recall@20")
    ax2.set_ylabel("val Recall@20", color="#C99A06")
    ax1.set_title("Two-tower training (Yelp proxy)")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def run_e1(data) -> None:
    cfg = _best_config()
    model, hist, summ = train(cfg, data)
    save(model, cfg, hist)
    plot_curves(hist, FIGURES / "two_tower_training_curves.png")
    rows = {}
    for split in ("test", "cold"):
        s = data.splits[split]
        scorers = {"random": random_scorer(data), "popularity": popularity_scorer(data),
                   "content_only": content_scorer(data, s), "two_tower": two_tower_scorer(model, data, s)}
        rows[split] = {name: evaluate(fn, s, data.n_items, data.pop) for name, fn in scorers.items()}
        for name, m in rows[split].items():
            print(f"[{split}] {name:12s} recall@10={m['recall@10']:.4f} recall@20={m['recall@20']:.4f} "
                  f"ndcg@10={m['ndcg@10']:.4f} mrr={m['mrr@100']:.4f} cov={m['coverage@10']:.3f}")
    _write("e1_recommender.json", {"config": asdict(cfg), "training": summ, "curve": hist, "results": rows,
                                   "pending": "two_tower + LinUCB offline replay (Phase 2b)"})


def run_e2(data) -> None:
    base = _best_config()
    out = []
    for use_text, loss in itertools.product((True, False), ("softmax", "bpr")):
        cfg = replace(base, use_item_text=use_text, loss=loss)
        model, hist, summ = train(cfg, data, log=False)
        m = evaluate(two_tower_scorer(model, data, data.splits["test"]), data.splits["test"], data.n_items, data.pop)
        out.append({"item_text": use_text, "loss": loss, "test": m, "epochs": summ["epochs_run"]})
        print(f"item_text={use_text} loss={loss}: ndcg@10={m['ndcg@10']:.4f} recall@20={m['recall@20']:.4f}")
    _write("e2_ablation.json", {"split": "test", "base_config": asdict(base), "results": out})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experiment", choices=["e1", "e2", "e3", "all"])
    args = ap.parse_args()
    torch.manual_seed(0)
    np.random.seed(0)
    data = to_device(load_yelp(), device())
    print(f"{data.n_users} users, {data.n_items} items, {len(data.train_u)} train interactions, device {device()}")
    for e in (["e3", "e1", "e2"] if args.experiment == "all" else [args.experiment]):
        {"e1": run_e1, "e2": run_e2, "e3": run_e3}[e](data)


if __name__ == "__main__":
    main()

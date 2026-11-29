# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Datasets for the recommender: item features, user histories and evaluation splits.

Features follow the two-tower spec (APP_BLUEPRINT.md §12.2) so the same towers serve Yelp (training proxy)
and Durham quests (serving):
- item: category (12), cost (4), setting (3), group (4), minutes bucket (6), effort (3), each with an extra
  "unknown" index (Yelp has no setting/group/minutes/effort), plus a frozen 384-d text embedding.
- user (static part, 28-d): category distribution (12) · budget distribution (4) · mobility (4) · group (4) ·
  time (4). From history on Yelp; from onboarding answers on Sidequest (mobility/group/time are zero on Yelp).
  Plus mean history text embedding (384) and mean history item vector (computed by the model, stop-grad).

Evaluation splits (from data/yelp.py): `val` = history train → targets val; `test` = history train+val →
targets test; `cold` = held-out users, history = their first 30% (like onboarding), targets = the rest."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import torch

from ..config import PROCESSED_DIR
from ..taxonomy import CATEGORIES

CATS = list(CATEGORIES)
VOCAB = {"cat": 13, "cost": 5, "setting": 4, "group": 5, "minutes": 7, "effort": 4}  # last index = unknown
UNKNOWN = {k: v - 1 for k, v in VOCAB.items()}
USER_STATIC_DIM = 12 + 4 + 4 + 4 + 4
YELP_DIR = PROCESSED_DIR / "yelp"


@dataclass
class Split:
    """CSR-style histories and targets for a set of evaluation users."""
    users: np.ndarray
    hist_ptr: np.ndarray
    hist_idx: np.ndarray
    tgt_ptr: np.ndarray
    tgt_idx: np.ndarray

    def __len__(self) -> int:
        return len(self.users)

    def targets(self, k: int) -> np.ndarray:
        return self.tgt_idx[self.tgt_ptr[k]:self.tgt_ptr[k + 1]]


@dataclass
class RecData:
    n_users: int
    n_items: int
    item_feats: dict[str, torch.Tensor]   # name → LongTensor (n_items,)
    text_emb: torch.Tensor                # (n_items, 384) float
    cat_onehot: torch.Tensor              # (n_items, 12)
    price_onehot: torch.Tensor            # (n_items, 4), zeros when price unknown
    train_u: np.ndarray                   # training interactions (positives)
    train_i: np.ndarray
    pop: np.ndarray                       # positive count per item in train
    splits: dict[str, Split]
    item_ids: list[str]


def _csr(groups: dict[int, list[int]], users: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ptr = np.zeros(len(users) + 1, dtype=np.int64)
    idx = []
    for k, u in enumerate(users):
        items = groups.get(int(u), [])
        idx.extend(items)
        ptr[k + 1] = ptr[k] + len(items)
    return ptr, np.asarray(idx, dtype=np.int64)


def item_text(row) -> str:
    price = "$" * int(row["price"]) if pd.notna(row["price"]) else "price unknown"
    return f"{row['name']}. {row['yelp_categories']}. {price}."


def build(items: pd.DataFrame, inter: pd.DataFrame, text_emb: np.ndarray, cold_hist_frac: float = 0.3) -> RecData:
    """items: item_id, category, price; inter: user_id, item_id, ts, split (train/val/test/cold)."""
    items = items.reset_index(drop=True)
    item_index = {iid: k for k, iid in enumerate(items["item_id"])}
    users = sorted(inter["user_id"].unique())
    user_index = {uid: k for k, uid in enumerate(users)}
    inter = inter.assign(u=inter["user_id"].map(user_index), i=inter["item_id"].map(item_index))
    inter = inter.sort_values(["u", "ts", "i"]).reset_index(drop=True)
    n_items = len(items)

    cat = torch.tensor([CATS.index(c) if c in CATS else UNKNOWN["cat"] for c in items["category"]])
    price = items["price"].to_numpy()
    cost = torch.tensor([int(p) - 1 if pd.notna(p) and 1 <= p <= 4 else UNKNOWN["cost"] for p in price])
    unk = lambda k: torch.full((n_items,), UNKNOWN[k], dtype=torch.long)  # noqa: E731
    feats = {"cat": cat, "cost": cost, "setting": unk("setting"), "group": unk("group"),
             "minutes": unk("minutes"), "effort": unk("effort")}
    cat_oh = torch.zeros(n_items, 12)
    known = cat < 12
    cat_oh[known.nonzero().squeeze(1), cat[known]] = 1.0
    price_oh = torch.zeros(n_items, 4)
    pk = cost < 4
    price_oh[pk.nonzero().squeeze(1), cost[pk]] = 1.0

    train = inter[inter["split"] == "train"]
    pop = np.bincount(train["i"].to_numpy(), minlength=n_items)

    def groups(df) -> dict[int, list[int]]:
        return df.groupby("u")["i"].apply(list).to_dict()

    splits = {}
    g_train, g_val, g_test = groups(train), groups(inter[inter["split"] == "val"]), groups(inter[inter["split"] == "test"])
    val_users = np.array(sorted(g_val))
    hp, hi = _csr(g_train, val_users)
    tp, ti = _csr(g_val, val_users)
    splits["val"] = Split(val_users, hp, hi, tp, ti)
    test_users = np.array(sorted(g_test))
    g_tv = {u: g_train.get(u, []) + g_val.get(u, []) for u in test_users}
    hp, hi = _csr(g_tv, test_users)
    tp, ti = _csr(g_test, test_users)
    splits["test"] = Split(test_users, hp, hi, tp, ti)
    cold = inter[inter["split"] == "cold"]
    g_cold = groups(cold)  # chronological (sorted above)
    cold_users = np.array(sorted(g_cold))
    ch, ct = {}, {}
    for u in cold_users:
        seq = g_cold[u]
        k = max(1, int(round(cold_hist_frac * len(seq))))
        ch[u], ct[u] = seq[:k], seq[k:]
    hp, hi = _csr(ch, cold_users)
    tp, ti = _csr(ct, cold_users)
    splits["cold"] = Split(cold_users, hp, hi, tp, ti)

    return RecData(len(users), n_items, feats, torch.from_numpy(text_emb).float(), cat_oh, price_oh,
                   train["u"].to_numpy().copy(), train["i"].to_numpy().copy(), pop, splits, list(items["item_id"]))


def load_yelp(model_name: str | None = None) -> RecData:
    from .embed import DEFAULT_MODEL, embed_texts
    items = pd.read_parquet(YELP_DIR / "items.parquet")
    inter = pd.read_parquet(YELP_DIR / "interactions.parquet")
    emb = embed_texts([item_text(r) for _, r in items.iterrows()], YELP_DIR, model_name or DEFAULT_MODEL)
    return build(items, inter, emb)


def aggregate_history(data: RecData, rows: torch.Tensor, items: torch.Tensor, n_rows: int,
                      item_vecs: torch.Tensor | None = None) -> dict[str, torch.Tensor]:
    """Sum per-row history statistics. rows[k] is the user row of history item items[k]."""
    dev = data.text_emb.device
    out = {
        "n": torch.zeros(n_rows, device=dev).index_add_(0, rows, torch.ones(len(rows), device=dev)),
        "cat": torch.zeros(n_rows, 12, device=dev).index_add_(0, rows, data.cat_onehot[items]),
        "price": torch.zeros(n_rows, 4, device=dev).index_add_(0, rows, data.price_onehot[items]),
        "text": torch.zeros(n_rows, data.text_emb.shape[1], device=dev).index_add_(0, rows, data.text_emb[items]),
    }
    if item_vecs is not None:
        out["iv"] = torch.zeros(n_rows, item_vecs.shape[1], device=dev).index_add_(0, rows, item_vecs[items])
    return out


def user_features(sums: dict[str, torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None]:
    """Turn history sums into (static 28-d, mean text, mean item vector). Empty history → zeros."""
    n = sums["n"].clamp(min=1).unsqueeze(1)
    cat = sums["cat"] / n
    price = sums["price"] / sums["price"].sum(1, keepdim=True).clamp(min=1)
    pad = torch.zeros(cat.shape[0], 12, device=cat.device)  # mobility, group, time: unknown on Yelp
    static = torch.cat([cat, price, pad], dim=1)
    iv = sums["iv"] / n if "iv" in sums else None
    return static, sums["text"] / n, iv


def split_history_tensors(split: Split, device) -> tuple[torch.Tensor, torch.Tensor]:
    rows = np.repeat(np.arange(len(split)), np.diff(split.hist_ptr))
    return torch.from_numpy(rows).to(device), torch.from_numpy(split.hist_idx).to(device)


def to_device(data: RecData, device) -> RecData:
    data.item_feats = {k: v.to(device) for k, v in data.item_feats.items()}
    data.text_emb, data.cat_onehot, data.price_onehot = (t.to(device) for t in (data.text_emb, data.cat_onehot, data.price_onehot))
    return data

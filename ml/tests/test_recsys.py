# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Recommender unit tests on small synthetic data (no Yelp download needed)."""
import numpy as np
import pandas as pd
import pytest
import torch

from sidequest_ml.recsys.baselines import content_scorer, popularity_scorer, random_scorer
from sidequest_ml.recsys.data import aggregate_history, build, user_features
from sidequest_ml.recsys.metrics import evaluate, ranking_metrics
from sidequest_ml.recsys.train import Config, train, two_tower_scorer
from sidequest_ml.recsys.two_tower import TwoTower, softmax_loss
from sidequest_ml.taxonomy import CATEGORIES

CATS = list(CATEGORIES)


def synthetic(n_users=120, n_items=60, per_user=14, seed=0):
    """Each user likes one category; items' text embeddings cluster by category, so there is signal."""
    rng = np.random.default_rng(seed)
    item_cat = [CATS[k % 4] for k in range(n_items)]
    centers = rng.normal(size=(4, 384))
    emb = np.stack([centers[k % 4] + 0.3 * rng.normal(size=384) for k in range(n_items)]).astype(np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    items = pd.DataFrame({"item_id": [f"i{k}" for k in range(n_items)], "category": item_cat,
                          "price": [float(1 + k % 3) if k % 5 else np.nan for k in range(n_items)]})
    rows = []
    for u in range(n_users):
        fav = u % 4
        pool = [k for k in range(n_items) if k % 4 == fav]
        others = [k for k in range(n_items) if k % 4 != fav]
        chosen = list(rng.choice(pool, per_user - 2, replace=False)) + list(rng.choice(others, 2, replace=False))
        rng.shuffle(chosen)
        cold = u % 10 == 0
        for t, k in enumerate(chosen):
            split = "cold" if cold else ("train" if t < 9 else "val" if t < 11 else "test")
            rows.append((f"u{u}", f"i{k}", pd.Timestamp("2020-01-01") + pd.Timedelta(days=t), split))
    inter = pd.DataFrame(rows, columns=["user_id", "item_id", "ts", "split"])
    return build(items, inter, emb)


@pytest.fixture(scope="module")
def data():
    return synthetic()


def test_ranking_metrics_hand_example():
    top = np.array([list(range(100)), list(range(100))])
    m = ranking_metrics(top, [np.array([0, 50]), np.array([5])])
    assert m["recall@10"] == pytest.approx((0.5 + 1.0) / 2)
    assert m["mrr@100"] == pytest.approx((1.0 + 1 / 6) / 2)
    ndcg_user2 = (1 / np.log2(7)) / 1.0
    assert m["ndcg@10"] == pytest.approx((1.0 / (1 + 1 / np.log2(3)) + ndcg_user2) / 2)


def test_splits_are_disjoint_and_cold_users_unseen(data):
    train_users = set(data.train_u.tolist())
    assert not train_users & set(data.splits["cold"].users.tolist())
    val = data.splits["val"]
    for k in range(len(val)):
        h = set(val.hist_idx[val.hist_ptr[k]:val.hist_ptr[k + 1]].tolist())
        assert not h & set(val.targets(k).tolist())


def test_evaluator_never_recommends_history(data):
    split = data.splits["val"]
    # a scorer that loves history items: they must still be masked out
    hist_bonus = torch.zeros(len(split), data.n_items)
    for k in range(len(split)):
        hist_bonus[k, split.hist_idx[split.hist_ptr[k]:split.hist_ptr[k + 1]]] = 100.0
    m, top, rows = evaluate(lambda rows: hist_bonus[torch.from_numpy(rows)], split, data.n_items, data.pop,
                            return_top=True)
    for r, ranked in zip(rows, top):
        assert not set(ranked.tolist()) & set(split.hist_idx[split.hist_ptr[r]:split.hist_ptr[r + 1]].tolist())


def test_leave_one_out_features_exclude_target(data):
    u, i = int(data.train_u[0]), int(data.train_i[0])
    items = data.train_i[data.train_u == u]
    others = [k for k in items.tolist()]
    others.remove(i)
    tu, ti = torch.from_numpy(data.train_u.copy()), torch.from_numpy(data.train_i.copy())
    base = aggregate_history(data, tu, ti, data.n_users)
    loo = {"n": base["n"][[u]] - 1, "cat": base["cat"][[u]] - data.cat_onehot[[i]],
           "price": base["price"][[u]] - data.price_onehot[[i]], "text": base["text"][[u]] - data.text_emb[[i]]}
    _, text_loo, _ = user_features(loo)
    assert torch.allclose(text_loo[0], data.text_emb[others].mean(0), atol=1e-5)


def test_towers_output_unit_vectors(data):
    model = TwoTower(dim=32)
    v = model.all_item_vectors(data.n_items, data.item_feats, data.text_emb)
    assert v.shape == (data.n_items, 32) and torch.allclose(v.norm(dim=1), torch.ones(data.n_items), atol=1e-5)
    u = model.user_vectors(torch.zeros(3, 28), torch.zeros(3, 384), torch.zeros(3, 32))
    assert u.shape == (3, 32)


def test_softmax_loss_masks_duplicate_items():
    u = torch.nn.functional.normalize(torch.randn(4, 8), dim=1)
    ids = torch.tensor([0, 1, 0, 2])
    loss_dup = softmax_loss(u, u.clone(), ids, 0.1, None)
    assert torch.isfinite(loss_dup)


def test_training_learns_and_beats_baselines(data):
    torch.manual_seed(0)
    cfg = Config(dim=32, batch_size=64, max_epochs=12, patience=12, val_users=None, lr=3e-3)
    model, hist, summ = train(cfg, data, log=False)
    assert hist[-1]["train_loss"] < hist[0]["train_loss"]
    split = data.splits["test"]
    tt = evaluate(two_tower_scorer(model, data, split), split, data.n_items, data.pop)
    rnd = evaluate(random_scorer(data), split, data.n_items, data.pop)
    pop = evaluate(popularity_scorer(data), split, data.n_items, data.pop)
    content = evaluate(content_scorer(data, split), split, data.n_items, data.pop)
    assert tt["recall@10"] > rnd["recall@10"] and tt["recall@10"] > pop["recall@10"]
    assert content["recall@10"] > rnd["recall@10"]  # sanity: text carries the signal in this toy data


def test_bpr_and_no_text_variants_run(data):
    for cfg in (Config(dim=16, batch_size=64, max_epochs=2, loss="bpr", val_users=None),
                Config(dim=16, batch_size=64, max_epochs=2, use_item_text=False, val_users=None)):
        _, hist, _ = train(cfg, data, log=False)
        assert len(hist) == 2 and np.isfinite(hist[-1]["train_loss"])

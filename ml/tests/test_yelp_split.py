# AI-assisted: Claude Code; reviewed/modified by Phey.
import pandas as pd

from sidequest_ml.data.yelp import k_core, map_categories, split


def synthetic(n_users=60, n_items=40, per_user=12, seed=0):
    import random
    rng = random.Random(seed)
    rows = []
    for u in range(n_users):
        items = rng.sample(range(n_items), per_user)
        for k, i in enumerate(items):
            rows.append((f"u{u}", f"i{i}", 5, pd.Timestamp("2020-01-01") + pd.Timedelta(days=k + rng.random())))
    return pd.DataFrame(rows, columns=["user_id", "item_id", "stars", "ts"])


def test_map_categories_first_rule_wins():
    assert map_categories("Restaurants, Food Trucks, Mexican") == "food_drink"
    assert map_categories("Museums, Art Galleries") == "history"
    assert map_categories("Dentists") is None
    assert map_categories(None) is None


def test_k_core_thresholds_hold():
    df = synthetic()
    df = pd.concat([df, pd.DataFrame([("lonely", "i0", 5, pd.Timestamp("2021-01-01"))], columns=df.columns)])
    core = k_core(df, min_user=5, min_item=10)
    assert (core["user_id"].value_counts() >= 5).all()
    assert (core["item_id"].value_counts() >= 10).all()
    assert "lonely" not in set(core["user_id"])


def test_split_is_chronological_and_cold_users_are_disjoint():
    out = split(synthetic(), cold_frac=0.1)
    cold = set(out.loc[out.split == "cold", "user_id"])
    warm = set(out.loc[out.split != "cold", "user_id"])
    assert cold and not (cold & warm)
    assert len(cold) == 6
    for _, g in out[out.split != "cold"].groupby("user_id"):
        assert set(g.split) == {"train", "val", "test"}
        assert g.loc[g.split == "train", "ts"].max() < g.loc[g.split == "val", "ts"].min()
        assert g.loc[g.split == "val", "ts"].max() < g.loc[g.split == "test", "ts"].min()
    warm_rows = out[out.split != "cold"]
    frac = warm_rows.split.value_counts(normalize=True)
    assert 0.6 < frac["train"] < 0.75 and frac["test"] > 0.1


def test_split_is_deterministic():
    a, b = split(synthetic()), split(synthetic())
    assert a.equals(b)

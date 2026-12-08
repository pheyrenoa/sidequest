# AI-assisted: Claude Code; reviewed/modified by Phey.
"""D2: Yelp Open Dataset → implicit-feedback interactions with warm and cold-start splits.

Download the dataset yourself (academic terms) and put these files in data/raw/yelp/:
    yelp_academic_dataset_business.json, yelp_academic_dataset_review.json

    python -m sidequest_ml.data.yelp

Steps (dataset D2, see docs/DATASET.md):
1. Keep activity-like businesses and map their categories to the Sidequest taxonomy.
2. Reviews with stars ≥ 4 are positives (implicit feedback).
3. Iterative k-core: users with ≥ 5 positives, items with ≥ 10 interactions.
4. Hold out 10% of users entirely (cold-start eval).
5. For the rest, split each user's interactions chronologically 70/15/15 (train/val/test).

Outputs to data/processed/yelp/: items.parquet, interactions.parquet (with a `split` column:
train / val / test / cold), stats.json."""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

import pandas as pd

from ..config import PROCESSED_DIR, RAW_DIR

YELP_RAW = RAW_DIR / "yelp"
OUT = PROCESSED_DIR / "yelp"

# Yelp category → Sidequest category. Businesses match on any of their categories; first
# rule in this order wins. Anything unmatched is dropped (not an "activity").
YELP_TO_SIDEQUEST: list[tuple[str, str]] = [
    ("Museums", "history"), ("Landmarks & Historical Buildings", "history"), ("Historical Tours", "history"),
    ("Art Galleries", "art_murals"), ("Public Art", "art_murals"), ("Art Classes", "art_murals"),
    ("Paint & Sip", "art_murals"), ("Pottery", "art_murals"),
    ("Bookstores", "books"), ("Libraries", "books"), ("Comic Books", "books"),
    ("Thrift Stores", "thrift_shopping"), ("Vintage & Consignment", "thrift_shopping"),
    ("Used, Vintage & Consignment", "thrift_shopping"), ("Vinyl Records", "thrift_shopping"),
    ("Flea Markets", "thrift_shopping"), ("Antiques", "thrift_shopping"),
    ("Escape Games", "games_puzzles"), ("Arcades", "games_puzzles"), ("Board Game Cafes", "games_puzzles"),
    ("Bowling", "games_puzzles"), ("Mini Golf", "games_puzzles"), ("Trivia Hosts", "games_puzzles"),
    ("Hiking", "outdoors_trails"), ("Parks", "outdoors_trails"), ("Botanical Gardens", "outdoors_trails"),
    ("Dog Parks", "outdoors_trails"), ("Lakes", "outdoors_trails"), ("Beaches", "outdoors_trails"),
    ("Climbing", "fitness"), ("Rock Climbing", "fitness"), ("Yoga", "fitness"), ("Bike Rentals", "fitness"),
    ("Kayaking", "fitness"), ("Disc Golf", "fitness"), ("Trampoline Parks", "fitness"),
    ("Music Venues", "music_nightlife"), ("Jazz & Blues", "music_nightlife"), ("Comedy Clubs", "music_nightlife"),
    ("Performing Arts", "music_nightlife"), ("Cinema", "music_nightlife"), ("Karaoke", "music_nightlife"),
    ("Photography Tours", "photography"), ("Observatories", "photography"),
    ("Local Flavor", "hidden_gems"), ("Tours", "hidden_gems"), ("Farmers Market", "hidden_gems"),
    ("Food Trucks", "food_drink"), ("Desserts", "food_drink"), ("Ice Cream & Frozen Yogurt", "food_drink"),
    ("Coffee & Tea", "food_drink"), ("Cafes", "food_drink"), ("Bakeries", "food_drink"),
    ("Bubble Tea", "food_drink"), ("Donuts", "food_drink"),
]


def map_categories(cats: str | None) -> str | None:
    if not cats:
        return None
    have = {c.strip() for c in cats.split(",")}
    for yelp_cat, ours in YELP_TO_SIDEQUEST:
        if yelp_cat in have:
            return ours
    return None


def _price(attrs: dict | None) -> int | None:
    v = (attrs or {}).get("RestaurantsPriceRange2")
    try:
        return int(str(v).strip("'\""))
    except (TypeError, ValueError):
        return None


def load_items(path: Path = YELP_RAW / "yelp_academic_dataset_business.json") -> pd.DataFrame:
    rows = []
    with path.open() as f:
        for line in f:
            b = json.loads(line)
            cat = map_categories(b.get("categories"))
            if cat:
                rows.append({"item_id": b["business_id"], "name": b["name"], "category": cat,
                             "yelp_categories": b.get("categories"), "price": _price(b.get("attributes")),
                             "city": b.get("city"), "state": b.get("state"),
                             "lat": b.get("latitude"), "lng": b.get("longitude"),
                             "stars": b.get("stars"), "review_count": b.get("review_count")})
    return pd.DataFrame(rows)


def load_positives(item_ids: set[str], path: Path = YELP_RAW / "yelp_academic_dataset_review.json",
                   min_stars: int = 4) -> pd.DataFrame:
    """Streams the ~5 GB review file; keeps only positives on activity items."""
    rows = []
    with path.open() as f:
        for line in f:
            r = json.loads(line)
            if r["stars"] >= min_stars and r["business_id"] in item_ids:
                rows.append((r["user_id"], r["business_id"], r["stars"], r["date"]))
    df = pd.DataFrame(rows, columns=["user_id", "item_id", "stars", "ts"])
    df["ts"] = pd.to_datetime(df["ts"])
    # A user reviewing the same business twice counts once (earliest positive).
    return df.sort_values("ts").drop_duplicates(["user_id", "item_id"], keep="first").reset_index(drop=True)


def k_core(df: pd.DataFrame, min_user: int = 5, min_item: int = 10, max_iter: int = 50) -> pd.DataFrame:
    for _ in range(max_iter):
        before = len(df)
        icount = df["item_id"].map(df["item_id"].value_counts())
        df = df[icount >= min_item]
        ucount = df["user_id"].map(df["user_id"].value_counts())
        df = df[ucount >= min_user]
        if len(df) == before:
            return df.reset_index(drop=True)
    raise RuntimeError("k-core did not converge")


def split(df: pd.DataFrame, cold_frac: float = 0.10, ratios=(0.70, 0.15, 0.15), seed: int = 42) -> pd.DataFrame:
    """Adds a `split` column. Cold users are excluded from train entirely; warm users are split
    chronologically per user so validation/test interactions are always later than training ones."""
    assert abs(sum(ratios) - 1) < 1e-9
    users = sorted(df["user_id"].unique())
    rng = random.Random(seed)
    cold = set(rng.sample(users, k=round(cold_frac * len(users))))
    df = df.sort_values(["user_id", "ts", "item_id"]).copy()
    rank = df.groupby("user_id").cumcount()
    n = df["user_id"].map(df["user_id"].value_counts())
    # floor for train, at least one each for val and test (users have ≥ 5 interactions)
    n_train = (n * ratios[0]).astype(int).clip(lower=1)
    n_val = (n * ratios[1]).round().astype(int).clip(lower=1)
    n_train = n_train.where(n_train + n_val < n, n - 2)
    df["split"] = "test"
    df.loc[rank < n_train + n_val, "split"] = "val"
    df.loc[rank < n_train, "split"] = "train"
    df.loc[df["user_id"].isin(cold), "split"] = "cold"
    return df.reset_index(drop=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    items = load_items()
    n_category_items = len(items)
    pos = load_positives(set(items["item_id"]))
    core = k_core(pos)
    inter = split(core)
    items = items[items["item_id"].isin(set(inter["item_id"]))].reset_index(drop=True)
    items.to_parquet(OUT / "items.parquet", index=False)
    inter.to_parquet(OUT / "interactions.parquet", index=False)
    stats = {
        "items_after_category_filter": int(n_category_items),
        "positives_before_kcore": int(len(pos)),
        "interactions": int(len(inter)),
        "users": int(inter["user_id"].nunique()),
        "items": int(inter["item_id"].nunique()),
        "split_counts": {k: int(v) for k, v in Counter(inter["split"]).items()},
        "cold_users": int(inter.loc[inter["split"] == "cold", "user_id"].nunique()),
        "by_category": {k: int(v) for k, v in items["category"].value_counts().items()},
    }
    (OUT / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()

# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Neighbor retrieval: geo filter + dense ordering (E5 winner), and RRF sanity."""
import numpy as np

from sidequest_ml.retrieval.hybrid import retrieve_neighbors, rrf


def _place(ref, lat, lng, name):
    return {"source_ref": ref, "lat": lat, "lng": lng, "name": name, "category": "food_drink"}


def _fake_embed(texts):
    # "coffee" texts point one way, everything else another; normalized.
    v = np.array([[1.0, 0.1] if "coffee" in t.lower() else [0.1, 1.0] for t in texts])
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def test_retrieve_neighbors_filters_by_radius_and_orders_by_similarity():
    target = _place("t", 36.0, -78.9, "Coffee Roasters")
    places = [target,
              _place("near_other", 36.0005, -78.9, "Tire Shop"),
              _place("near_coffee", 36.001, -78.9, "Coffee Bar"),
              _place("far_coffee", 36.05, -78.9, "Coffee Far Away")]  # ~5.5 km, outside 600 m
    out = [p["source_ref"] for p in retrieve_neighbors(target, places, _fake_embed, top=4)]
    assert out == ["near_coffee", "near_other"]


def test_retrieve_neighbors_empty_when_nothing_nearby():
    target = _place("t", 36.0, -78.9, "Lonely")
    assert retrieve_neighbors(target, [target], _fake_embed) == []


def test_rrf_prefers_items_ranked_high_in_both():
    a = np.array([3.0, 2.0, 1.0])
    b = np.array([2.5, 3.0, 0.0])
    assert int(np.argmin(-rrf(a, b))) in (0, 1) and int(np.argmax(-rrf(a, b))) == 2

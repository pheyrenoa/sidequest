# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Torch-free serving towers: feature layout and output shape/normalization (exactness vs torch is checked by
`serving.export` itself before it writes anything)."""
import numpy as np
import pytest

from sidequest_ml.config import REPO_ROOT
from sidequest_ml.serving.features import Towers, quest_text, user_static

TOWERS = REPO_ROOT / "services" / "api" / "app" / "artifacts" / "towers.npz"


def test_user_static_layout():
    x = user_static(["books", "food_drink", "not_a_category"], "splurge")
    assert x.shape == (28,) and np.isclose(x[:12].sum(), 1.0) and x[12 + 2] == 1.0 and not x[16:].any()


def test_quest_text():
    assert quest_text({"title": "T", "hook": "H.", "steps": ["a", "b"]}) == "T. H. a b"


@pytest.mark.skipif(not TOWERS.exists(), reason="towers.npz not exported")
def test_towers_unit_vectors():
    t = Towers(TOWERS)
    iv = t.item_vector(np.ones(384, np.float32) / np.sqrt(384), "books", "free")
    uv = t.user_vector(user_static(["books"], None), None, None)
    assert iv.shape == uv.shape == (t.dim,) and np.isclose(np.linalg.norm(iv), 1) and np.isclose(np.linalg.norm(uv), 1)

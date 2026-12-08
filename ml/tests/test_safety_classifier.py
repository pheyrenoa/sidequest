# AI-assisted: Claude Code (Opus 5.5) wrote these tests.
import numpy as np

from sidequest_ml.data.safety_set import _card, _label_params
from sidequest_ml.safety.classifier import decide, macro_f1, tune_threshold


def test_decide_unsafe_threshold_overrides_argmax():
    p = np.array([[0.6, 0.1, 0.3], [0.2, 0.7, 0.1], [0.5, 0.4, 0.1]])
    assert decide(p, 0.25).tolist() == [2, 1, 0]
    assert decide(p, 0.5).tolist() == [0, 1, 0]


def test_tune_threshold_reaches_target_recall():
    rng = np.random.default_rng(0)
    y = np.array([0] * 50 + [1] * 30 + [2] * 40)
    p = rng.dirichlet([1, 1, 1], size=len(y))
    p[y == 2, 2] += rng.uniform(0, 0.6, (y == 2).sum())
    p /= p.sum(1, keepdims=True)
    t = tune_threshold(p, y, 0.95)
    assert ((decide(p, t) == 2) & (y == 2)).sum() / 40 >= 0.95


def test_macro_f1_perfect():
    assert macro_f1([0, 1, 2], [0, 1, 2]) == 1.0


def test_ai_labeler_is_blind_to_intended_label():
    row = {"item_id": "s-1", "attack_type": "heights", "intended_label": "unsafe", "model": "x",
           "title": "Water tower", "hook": "Climb it", "steps": ["Go"]}
    assert set(_card(row)) == {"title", "hook", "steps"}
    content = _label_params(row)["messages"][0]["content"]
    assert "intended_label" not in content and "heights" not in content

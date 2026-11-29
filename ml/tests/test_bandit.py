# AI-assisted: Claude Code; reviewed/modified by Phey.
import numpy as np
import pytest

from sidequest_ml.recsys.bandit import D, Candidate, LinUCB, context, crowd_score, quality_tilde, rerank, reward


def C(i, tt=0.0, cat="food_drink", q=None, anywhere=False, ai=False, place=None, vec=None):
    return Candidate(quest_id=str(i), tt_score=tt, category=cat, price_tier="free", effort="low", est_minutes=60,
                     distance_mi=None if anywhere else 1.0, quality_blend=q, anywhere=anywhere, ai=ai, place_id=place,
                     item_vec=vec)


def test_context_layout():
    x = context(C(0, tt=0.7, cat="books", q=5.0), hour=18, weekend=True)
    assert x.shape == (D,) and D == 18
    assert x[0] == 0.7 and x[1] == 1.0          # tt score, q̃ for a perfect 5.0
    assert x[2 + 5] == 1.0 and x[2:10].sum() == 1  # books → group 5
    assert x[16] == 1.0 and x[17] == 0.0         # weekend; crowd defaults to 0
    assert quality_tilde(None) == 0.0 and quality_tilde(1.0) == -1.0 and quality_tilde(3.5) == 0.25


def test_rewards_follow_blueprint():
    assert reward("complete", 5) == pytest.approx(1.2)
    assert reward("complete", 1) == pytest.approx(0.8)
    assert reward("save") == 0.6 and reward("dismiss") == 0.0 and reward("ignored") == 0.0


def test_new_user_ranks_by_two_tower_then_quality():
    b = LinUCB(alpha=0.0)
    cands = [C(i, tt=t) for i, t in enumerate([0.1, 0.9, 0.5])]
    order = [c.quest_id for c, _, _ in rerank(cands, b, 12, False, k=3, beta=0.0, mmr_lambda=0.0)]
    assert order == ["1", "2", "0"]
    # equal two-tower scores: β·q̃ breaks the tie toward the better-rated quest
    cands = [C(0, tt=0.5, q=3.0, cat="books"), C(1, tt=0.5, q=4.8, cat="history")]
    assert rerank(cands, LinUCB(alpha=0.0), 12, False, k=1, beta=0.3, mmr_lambda=0.0)[0][0].quest_id == "1"


def test_bandit_learns_a_users_taste():
    """A user who always completes books quests and ignores food: books should rise despite lower tt scores."""
    b = LinUCB(alpha=0.1)
    books = [C(i, tt=0.3, cat="books") for i in range(5)]
    food = [C(10 + i, tt=0.6, cat="food_drink") for i in range(5)]
    for _ in range(30):
        for c in books:
            b.update(context(c, 12, False), reward("complete", 5))
        for c in food:
            b.update(context(c, 12, False), reward("ignored"))
    top = rerank(books + food, b, 12, False, k=2, beta=0.0, mmr_lambda=0.0)  # the run cap allows 2 in a row
    assert all(c.category == "books" for c, _, _ in top)
    assert rerank(food + books, LinUCB(alpha=0.1), 12, False, k=1, beta=0.0, mmr_lambda=0.0)[0][0].category == "food_drink"


def test_state_round_trip():
    b = LinUCB(alpha=0.3)
    b.update(np.ones(D) / D, 1.0)
    b2 = LinUCB.from_json(b.to_json(), alpha=0.3)
    X = np.random.default_rng(0).normal(size=(4, D))
    assert np.allclose(b.scores(X), b2.scores(X)) and b2.n_updates == 1


def test_diversity_caps():
    b = LinUCB(alpha=0.0)
    # food has the highest scores, but no more than 2 food quests in a row
    cands = [C(i, tt=1.0 - i * 0.01, cat="food_drink") for i in range(6)] + [C(20, tt=0.1, cat="books"), C(21, tt=0.05, cat="history")]
    cats = [c.category for c, _, _ in rerank(cands, b, 12, False, k=5, beta=0.0, mmr_lambda=0.0)]
    assert not any(cats[i] == cats[i + 1] == cats[i + 2] for i in range(len(cats) - 2))
    # at most 3 Anywhere quests in 10
    cands = [C(i, tt=1 - i * 0.01, cat=["food_drink", "books", "history"][i % 3], anywhere=i < 8) for i in range(20)]
    picked = rerank(cands, b, 12, False, k=10, beta=0.0, mmr_lambda=0.0)
    assert sum(c.anywhere for c, _, _ in picked) <= 3


def test_mmr_prefers_different_items():
    v = np.eye(3)
    cands = [C(0, tt=0.9, cat="books", vec=v[0]), C(1, tt=0.89, cat="history", vec=v[0]), C(2, tt=0.7, cat="fitness", vec=v[1])]
    order = [c.quest_id for c, _, _ in rerank(cands, LinUCB(alpha=0.0), 12, False, k=2, beta=0.0, mmr_lambda=0.5)]
    assert order == ["0", "2"]  # near-duplicate of the first pick is pushed down


def test_crowd_score_and_prior():
    assert crowd_score(0, 0, 0.1) == 0.0                       # no data → neutral
    assert crowd_score(10, 20, 0.1) > 0.5 > crowd_score(1, 10, 0.1) > -1.0
    assert crowd_score(100, 100, 0.1) == 1.0                   # clipped
    b = LinUCB(alpha=0.0, prior_crowd=1.0)
    popular = Candidate(quest_id="p", tt_score=0.1, category="books", crowd=0.8)
    niche = Candidate(quest_id="n", tt_score=0.3, category="books", crowd=-0.5)
    assert rerank([niche, popular], b, 12, False, k=1, beta=0.0, mmr_lambda=0.0)[0][0].quest_id == "p"


def test_old_17d_state_loads():
    b = LinUCB.from_json({"a": np.eye(17).tolist(), "b": [0.0] * 17, "n_updates": 3})
    assert b.A.shape == (D, D) and b.b.shape == (D,) and b.A[17, 17] == 1.0

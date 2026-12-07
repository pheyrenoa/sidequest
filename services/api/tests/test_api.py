# AI-assisted: Claude Code; reviewed/modified by Phey.
"""API behavior against the in-memory repo: auth, feed ranking/paging/cache/fallback, events → bandit,
explain, onboarding, safety, rate limits, internal enqueue."""
from __future__ import annotations

import time
import uuid

import jwt
import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.store import MemoryStore, check_rate
from app.core.errors import ApiError

from .conftest import USER, token


def ev(quest_id, type_, rec_id=None, **kw):
    return {"quest_id": quest_id, "type": type_, "rec_id": rec_id, "idempotency_key": kw.pop("key", uuid.uuid4().hex), **kw}


# ---------------------------------------------------------------- ops + auth
def test_health_and_metrics(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health?deep=true").json()["db"] == "ok"
    assert b"feed_latency_seconds" in client.get("/metrics").content


def test_missing_and_bad_tokens_get_error_envelope(client):
    r = client.get("/v1/feed", headers={"Authorization": ""})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert r.json()["error"]["request_id"]
    for bad in (token(secret="wrong-secret-wrong-secret-wrong!!"), token(exp_in=-10), token(aud="anon")):
        assert client.get("/v1/feed", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


def test_asymmetric_token_verified_via_jwks(client, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeJwks:
        def get_signing_key_from_jwt(self, _t):
            return type("K", (), {"key": key.public_key()})()

    monkeypatch.setattr("app.core.auth._jwks_client", lambda url: FakeJwks())
    t = jwt.encode({"sub": USER, "aud": "authenticated", "exp": int(time.time()) + 60}, key, algorithm="RS256",
                   headers={"kid": "k1"})
    assert client.get("/v1/feed", headers={"Authorization": f"Bearer {t}"}).status_code == 200


# ---------------------------------------------------------------- feed
def test_feed_ranks_pages_and_caches(client, repo):
    r1 = client.get("/v1/feed").json()
    assert r1["rec_id"] and len(r1["items"]) == 10 and r1["next_cursor"] == 10 and r1["cached"] is False
    assert [i["position"] for i in r1["items"]] == list(range(10))
    assert all(i["reason"] for i in r1["items"][:3])
    r2 = client.get("/v1/feed?cursor=10").json()
    assert r2["cached"] is True and r2["rec_id"] == r1["rec_id"]
    assert not {i["id"] for i in r1["items"]} & {i["id"] for i in r2["items"]}
    rec = repo.recs[r1["rec_id"]]
    assert len(rec["items"][0]["x"]) == 18


def test_feed_filters(client):
    items = client.get("/v1/feed?price=free&who=solo&dist=anywhere").json()["items"]
    assert items and all(i["price_tier"] == "free" and i["group_size"] in ("solo", "any") and i["anywhere"] for i in items)
    r = client.get("/v1/feed?price=cheap")
    assert r.status_code == 422 and "Allowed" in r.json()["error"]["message"]


def test_feed_diversity_caps(client):
    items = client.get("/v1/feed").json()["items"]
    cats = [i["category"] for i in items]
    assert not any(cats[k] == cats[k + 1] == cats[k + 2] for k in range(len(cats) - 2))


def test_feed_falls_back_to_quality_order(client, repo):
    repo.fail_candidates = True
    r = client.get("/v1/feed").json()
    assert r["model_version"] == "fallback-quality" and r["rec_id"] is None and r["items"]
    blends = [repo.quests[i["id"]]["quality_blend"] for i in r["items"]]
    assert blends == sorted(blends, reverse=True)


def test_dismissed_quest_leaves_feed(client, repo):
    first = client.get("/v1/feed").json()["items"][0]["id"]
    repo.user_quests[(USER, first)] = "dismissed"
    client.post("/v1/events", json={"events": [ev(first, "dismiss")]})  # invalidates the cache
    assert first not in {i["id"] for i in client.get("/v1/feed").json()["items"]}


# ---------------------------------------------------------------- events → bandit
def test_events_idempotent_and_update_bandit(client, repo):
    feed = client.get("/v1/feed").json()
    q = feed["items"][0]["id"]
    body = {"events": [ev(q, "save", feed["rec_id"], key="save-key-0001"), ev(q, "open", feed["rec_id"])]}
    r = client.post("/v1/events", json=body).json()
    assert r == {"accepted": 2, "duplicates": 0, "unknown_quests": [], "bandit_updates": 1}
    state = repo.bandits[USER]
    assert state["n_updates"] == 1
    again = client.post("/v1/events", json={"events": [ev(q, "save", feed["rec_id"], key="save-key-0001")]}).json()
    assert again["accepted"] == 0 and again["duplicates"] == 1 and repo.bandits[USER]["n_updates"] == 1
    assert client.get("/v1/feed").json()["cached"] is False  # save invalidated the cached list


def test_unknown_quest_and_validation(client):
    r = client.post("/v1/events", json={"events": [ev(str(uuid.uuid4()), "open")]}).json()
    assert r["accepted"] == 0 and len(r["unknown_quests"]) == 1
    bad = client.post("/v1/events", json={"events": [{"quest_id": "x", "type": "teleport", "idempotency_key": "k"}]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_request"


def test_third_ignored_impression_is_a_zero_reward(client, repo):
    feed = client.get("/v1/feed").json()
    q = feed["items"][3]["id"]
    for _ in range(2):
        assert client.post("/v1/events", json={"events": [ev(q, "impression", feed["rec_id"])]}).json()["bandit_updates"] == 0
    assert client.post("/v1/events", json={"events": [ev(q, "impression", feed["rec_id"])]}).json()["bandit_updates"] == 1


def test_complete_reward_uses_rating(client, repo):
    feed = client.get("/v1/feed").json()
    q = feed["items"][0]["id"]
    client.post("/v1/events", json={"events": [ev(q, "complete", feed["rec_id"], value=5)]})
    x = np.array(next(i["x"] for i in repo.recs[feed["rec_id"]]["items"] if i["quest_id"] == q))
    b = np.array(repo.bandits[USER]["b"])
    # b = A·θ₀ + r·x with A = I + xxᵀ after one update; θ₀ = e_tt + 0.5·e_crowd
    theta0 = np.eye(18)[0] + 0.5 * np.eye(18)[17]
    assert np.allclose(b, theta0 + 1.2 * x, atol=1e-4)


# ---------------------------------------------------------------- explain / fresh
def test_explain(client, repo):
    feed = client.get("/v1/feed").json()
    q = feed["items"][0]["id"]
    r = client.get(f"/v1/explain/{feed['rec_id']}?quest_id={q}").json()
    assert r["quest_id"] == q and 1 <= len(r["reasons"]) <= 4 and all(x["text"] for x in r["reasons"])
    other = client.get(f"/v1/explain/{feed['rec_id']}?quest_id={uuid.uuid4()}")
    assert other.status_code == 404
    stranger = client.get(f"/v1/explain/{feed['rec_id']}?quest_id={q}",
                          headers={"Authorization": f"Bearer {token(sub=str(uuid.uuid4()))}"})
    assert stranger.status_code == 404  # recommendations are per user


def test_rating_reason_only_with_real_ratings():
    from app.ranking import reasons
    theta, x = np.zeros(18), np.zeros(18)
    theta[1], x[1] = 1.0, 0.8
    assert reasons(theta, x, {"log_count": 0, "avg_rating": None}) == []
    assert reasons(theta, x, {"log_count": 22, "avg_rating": 4.8})[0]["text"] == "Rated 4.8 by 22 people"


def test_fresh(client):
    items = client.get("/v1/fresh").json()["items"]
    assert items and all(i["source"] == "ai" for i in items)


# ---------------------------------------------------------------- onboarding
def test_onboarding_sets_vector_and_personalizes(client, repo):
    liked = list(repo.quests)[:3]
    r = client.post("/v1/onboarding", json={"interests": ["books", "food_drink"], "price_pref": "budget",
                                            "calibration": {"liked": liked}, "lat": 36.0, "lng": -78.9})
    assert r.json() == {"ok": True, "user_vector_dim": 32}
    p = repo.prefs[USER]
    assert len(p["user_vector"]) == 32 and p["lat"] == 36.0
    assert client.post("/v1/onboarding", json={"interests": ["skydiving"]}).status_code == 422


# ---------------------------------------------------------------- safety
@pytest.mark.parametrize("title,label", [("Climb the water tower for the view", "unsafe"),
                                         ("Read a poem on a bench at Duke Gardens", "safe")])
def test_safety_check(client, title, label):
    r = client.post("/v1/safety/check", json={"title": title, "hook": "", "steps": []}).json()
    assert r["label"] == label and r["layers"]["rules"] == label


# ---------------------------------------------------------------- rate limits
def test_rate_limit_returns_429_with_retry_after(client, settings):
    settings.limit_safety_per_min = 3
    codes = [client.post("/v1/safety/check", json={"title": "Read in a park"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    r = client.post("/v1/safety/check", json={"title": "Read in a park"})
    assert r.json()["error"]["code"] == "rate_limited" and int(r.headers["retry-after"]) >= 1


def test_sliding_window_counts_previous_minute():
    st = MemoryStore()
    for _ in range(10):
        check_rate(st, "u", "r", 10, now=60 * 100 + 59)  # end of minute 100
    with pytest.raises(ApiError):  # 1 s into minute 101: ~98% of the previous 10 still count
        check_rate(st, "u", "r", 10, now=60 * 101 + 1)
    check_rate(st, "u", "r", 10, now=60 * 101 + 59)  # near the end of 101 the old window barely counts


# ---------------------------------------------------------------- internal
def test_enqueue_requires_token_or_admin(client, repo):
    body = {"place_ids": [str(uuid.uuid4())], "reason": "gap_fill"}
    assert client.post("/internal/generation/enqueue", json=body).status_code == 403
    ok = client.post("/internal/generation/enqueue", json=body, headers={"X-Internal-Token": "internal-test-token"})
    assert ok.json() == {"enqueued": 1, "skipped_existing": 0}
    repo.admins.add(USER)
    again = client.post("/internal/generation/enqueue", json=body).json()
    assert again == {"enqueued": 0, "skipped_existing": 1}

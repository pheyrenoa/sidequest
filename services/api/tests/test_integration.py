# AI-assisted: Claude Code; reviewed/modified by Phey.
"""End-to-end against a local Supabase stack (real Postgres SQL, real ES256 JWTs via JWKS). Skipped unless set:

    supabase start … && supabase db reset          # from the repo root
    INTEGRATION_SUPABASE_URL=http://127.0.0.1:54321 \
    INTEGRATION_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres \
    INTEGRATION_PUBLISHABLE_KEY=<from `supabase status`> .venv/bin/pytest -q tests/test_integration.py
"""
from __future__ import annotations

import os
import uuid

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.core.store import MemoryStore
from app.main import create_app

SB = os.environ.get("INTEGRATION_SUPABASE_URL")
DB = os.environ.get("INTEGRATION_DATABASE_URL")
KEY = os.environ.get("INTEGRATION_PUBLISHABLE_KEY")
pytestmark = pytest.mark.skipif(not (SB and DB and KEY), reason="local Supabase not configured")


@pytest.fixture(scope="module")
def session():
    email = f"it-{uuid.uuid4().hex[:8]}@example.com"
    r = httpx.post(f"{SB}/auth/v1/signup", headers={"apikey": KEY}, json={"email": email, "password": "correct-horse-9"})
    r.raise_for_status()
    body = r.json()
    uid, tok = body["user"]["id"], body["access_token"]
    with psycopg.connect(DB) as c:
        c.execute("insert into profiles (id, username, display_name) values (%s, %s, 'Test')", (uid, f"it_{uid[:8]}"))
    s = Settings(_env_file=None, env="test", database_url=DB, supabase_url=SB, internal_api_token="it-token")
    app = create_app(s, store=MemoryStore())
    app.dependency_overrides[get_settings] = lambda: s
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {tok}"})
        yield client, uid
    with psycopg.connect(DB) as c:
        c.execute("delete from auth.users where id = %s", (uid,))


def test_end_to_end(session):
    client, uid = session
    assert client.get("/health?deep=true").json()["db"] == "ok"
    feed0 = client.get("/v1/feed").json()
    assert feed0["rec_id"] and len(feed0["items"]) == 10, feed0
    liked = [i["id"] for i in feed0["items"][:2]]
    assert client.post("/v1/onboarding", json={"interests": ["books", "food_drink"], "price_pref": "budget",
                                               "calibration": {"liked": liked}, "lat": 35.9966, "lng": -78.9018}
                       ).json()["user_vector_dim"] == 32
    feed = client.get("/v1/feed?dist=close,anywhere").json()
    assert feed["items"] and feed["cached"] is False
    for i in feed["items"]:
        assert i["anywhere"] or i["distance_mi"] <= 1.5
    page2 = client.get("/v1/feed?dist=close,anywhere&cursor=10").json()
    assert page2["cached"] is True
    q = feed["items"][0]["id"]
    ev = {"quest_id": q, "type": "save", "rec_id": feed["rec_id"], "idempotency_key": uuid.uuid4().hex}
    assert client.post("/v1/events", json={"events": [ev]}).json()["bandit_updates"] == 1
    assert client.post("/v1/events", json={"events": [ev]}).json()["duplicates"] == 1
    for _ in range(3):
        imp = {"quest_id": feed["items"][1]["id"], "type": "impression", "rec_id": feed["rec_id"],
               "idempotency_key": uuid.uuid4().hex}
        last = client.post("/v1/events", json={"events": [imp]}).json()
    assert last["bandit_updates"] == 1
    with psycopg.connect(DB) as c:
        assert c.execute("select n_updates from bandit_state where user_id = %s", (uid,)).fetchone()[0] == 2
    why = client.get(f"/v1/explain/{feed['rec_id']}?quest_id={q}").json()
    assert why["reasons"], why
    assert client.post("/v1/safety/check", json={"title": "Swim in the Eno quarry"}).json()["label"] == "unsafe"
    assert client.get("/v1/fresh").status_code == 200
    with psycopg.connect(DB) as c:
        place = str(c.execute("select id from places limit 1").fetchone()[0])
    r = client.post("/internal/generation/enqueue", json={"place_ids": [place], "reason": "gap_fill",
                                                          "generator_version": f"it-{uuid.uuid4().hex[:6]}"},
                    headers={"X-Internal-Token": "it-token"})
    assert r.json()["enqueued"] == 1

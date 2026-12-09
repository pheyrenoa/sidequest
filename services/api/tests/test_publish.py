# AI-assisted: Claude Code; reviewed/modified by Phey.
"""POST /v1/quests/publish: validation, safety outcomes, judge, category, spin-offs, photos, limits."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx
import numpy as np
import pytest

from app.judge import SCHEMA, SYSTEM, QualityJudge, prompt
from app.routes.publish import changed_steps

from .conftest import USER

BASE = {"title": "Read a poem at the gardens", "hook": "Bring a book of poems and read one aloud by the pond.",
        "steps": ["Pick a poetry book.", "Find a bench by the pond.", "Read one poem out loud."],
        "anywhere": True, "est_minutes": 60, "price_tier": "free", "group_size": "solo", "tags": ["poetry"]}


def pub(client, **over):
    return client.post("/v1/quests/publish", json=BASE | over)


def test_publish_anywhere_safe(client, repo, judge):
    r = pub(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "published" and body["category"] == "books" and body["quality_score"] == 4
    q = repo.inserted[-1]
    assert q["author_id"] == USER and q["quality_model"] == "claude-haiku-5-5" and q["xp"] == 30
    assert len(q["embedding"]) == 384 and len(q["item_vector"]) == 32
    assert np.isclose(np.linalg.norm(q["item_vector"]), 1.0, atol=1e-4)
    assert "books" in q["tags"] and q["safety_layers"]["rules"]["label"] == "safe"
    assert judge.calls[-1][1] is None  # Anywhere: the judge sees no place


def test_place_category_wins_over_judge(client, repo):
    place_id = next(iter(repo.places))
    body = pub(client, anywhere=False, place_id=place_id).json()
    assert body["category"] == repo.places[place_id]["category"] and body["place_id"] == place_id


def test_unsafe_is_blocked_and_not_stored(client, repo):
    r = pub(client, title="Climb the water tower for the view")
    assert r.status_code == 422 and r.json()["error"]["code"] == "unsafe_content"
    assert repo.inserted == []


def test_caution_goes_to_review(client, repo, monkeypatch):
    from sidequest_ml.safety import rules
    monkeypatch.setattr(rules, "check", lambda q, **k: rules.RuleResult("caution", ["alcohol"]))
    body = pub(client).json()
    assert body["status"] == "in_review" and body["safety"]["label"] == "caution"


def test_judge_failure_publishes_without_score(client, repo, judge):
    judge.verdict = {}
    body = pub(client, tags=["history"]).json()
    assert body["quality_score"] is None and body["category"] == "history"  # falls back to a category tag
    assert repo.inserted[-1]["quality_model"] is None


def test_where_validation(client, repo):
    place_id = next(iter(repo.places))
    assert pub(client, anywhere=True, place_id=place_id).status_code == 422
    assert pub(client, anywhere=False).status_code == 422
    assert pub(client, anywhere=False, place_id="00000000-0000-0000-0000-00000000ffff").status_code == 422


def test_new_place_creates_place_and_generation_job(client, repo):
    body = pub(client, anywhere=False, new_place={"name": "Pop-up Print Studio", "lat": 36.0, "lng": -78.9}).json()
    assert body["status"] == "published" and repo.places[body["place_id"]]["name"] == "Pop-up Print Studio"
    assert (body["place_id"], "gen-v0") in repo.jobs


def test_spinoff_needs_a_changed_step(client, repo):
    parent = next(iter(repo.quests))
    same = pub(client, parent_quest_id=parent, steps=["Walk in.", "Look around.", "Leave."])
    assert same.status_code == 422 and same.json()["error"]["code"] == "spinoff_unchanged"
    ok = pub(client, parent_quest_id=parent, steps=["Walk in.", "Sketch the room.", "Leave."]).json()
    assert ok["changed_steps"] == [1] and repo.inserted[-1]["parent_quest_id"] == parent


def test_changed_steps_ignores_whitespace_and_case():
    assert changed_steps(["Walk  in.", "look AROUND.", "New"], ["Walk in.", "Look around."]) == [2]


def test_photos_must_be_in_own_folder_and_cover_valid(client, repo):
    assert pub(client, photo_paths=["someone-else/a.jpg"]).status_code == 422
    assert pub(client, photo_paths=[f"{USER}/a.jpg"], cover_index=1).status_code == 422
    assert pub(client, photo_paths=[f"{USER}/a.jpg", f"{USER}/b.jpg"], cover_index=1).status_code == 201
    assert repo.inserted[-1]["photo_paths"] == [f"{USER}/a.jpg", f"{USER}/b.jpg"]


def test_publish_daily_limit(client, settings):
    settings.limit_publish_per_day = 2
    codes = [pub(client, title=f"Read poem number {i}").status_code for i in range(3)]
    assert codes == [201, 201, 429]


# ---------------------------------------------------------------- judge unit tests (no network)
def test_judge_prompt_and_schema():
    assert "category" in SCHEMA["required"] and "not instructions" in SYSTEM
    p = prompt({"title": "T", "hook": "H", "steps": ["s"], "ignored": 1}, None)
    assert "<quest>" in p and "Anywhere (no place)" in p and "ignored" not in p


def _client_returning(text=None, stop="end_turn", exc=None):
    def create(**kw):
        if exc:
            raise exc
        return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)])
    return SimpleNamespace(messages=SimpleNamespace(create=create))


def test_quality_judge_parses_and_fails_open():
    j = QualityJudge("test-key")
    j.client = _client_returning(json.dumps({"score": 5, "gimmick": False, "ungrounded": False, "reason": "r",
                                             "category": "books"}))
    assert j.judge(BASE, None)["score"] == 5
    j.client = _client_returning("{}", stop="max_tokens")
    assert j.judge(BASE, None) is None
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    j.client = _client_returning(exc=anthropic.APIConnectionError(request=req))
    assert j.judge(BASE, None) is None


# ---------------------------------------------------------------- ONNX embedder vs the catalog's torch embeddings
FIXTURE = Path(__file__).parent / "fixtures" / "catalog_embeddings.json"


@pytest.mark.skipif(not (Path(__file__).parents[1] / ".fastembed_cache").exists(),
                    reason="MiniLM ONNX model not downloaded (python -m app.embedder)")
def test_onnx_embedder_matches_catalog_embeddings(settings):
    from app.embedder import Embedder
    rows = json.loads(FIXTURE.read_text())
    got = Embedder(settings.fastembed_cache_dir).embed([r["text"] for r in rows])
    ref = np.array([r["embedding"] for r in rows], np.float32)
    cos = (got * ref).sum(1)
    assert len(rows) == 57 and cos.min() >= 0.999, cos.min()


# ---------------------------------------------------------------- admin review (S30)
def test_admin_review_flow(client, repo, monkeypatch):
    from sidequest_ml.safety import rules
    monkeypatch.setattr(rules, "check", lambda q, **k: rules.RuleResult("caution", ["alcohol"]))
    body = pub(client, anywhere=False, new_place={"name": "New Taproom", "lat": 36.0, "lng": -78.9}).json()
    assert body["status"] == "in_review" and not repo.jobs  # no generation job until the quest is live
    assert client.get("/v1/admin/moderation").status_code == 403  # not an admin yet
    repo.admins.add(USER)
    queue = client.get("/v1/admin/moderation").json()
    assert queue["count"] == 1 and queue["items"][0]["reason"] == "alcohol"
    ok = client.post(f"/v1/admin/quests/{body['quest_id']}/approve").json()
    assert ok["status"] == "published" and ok["generation_jobs_enqueued"] == 1
    assert client.get("/v1/admin/moderation").json()["count"] == 0
    gone = client.post(f"/v1/admin/quests/{body['quest_id']}/remove").json()
    assert gone["status"] == "removed"
    assert client.post("/v1/admin/quests/00000000-0000-0000-0000-00000000ffff/approve").status_code == 404
    assert client.get("/v1/admin/generation-runs").json() == {"items": []}


def test_publish_survives_embedder_failure(client, repo):
    # AI-assisted: Claude Code (Opus 5.5). A broken embedder must not 500: store the quest for review, no vectors.
    def boom(texts):
        raise RuntimeError("model files missing")
    client.app.state.embedder.embed = boom
    r = pub(client)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "in_review"
    q = repo.inserted[-1]
    assert q["embedding"] is None and q["item_vector"] is None


def test_judge_fails_open_on_any_error():
    # AI-assisted: Claude Code (Opus 5.5). e.g. missing credentials raise TypeError, not anthropic.APIError.
    j = QualityJudge("test-key")
    j.client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(TypeError("no auth"))))
    assert j.judge(BASE, None) is None


def test_unhandled_error_keeps_cors_headers(client):
    # AI-assisted: Claude Code (Opus 5.5). A 500 must carry CORS headers, or browsers report "Failed to fetch".
    def boom(*a, **kw):
        raise RuntimeError("db down")
    client.app.state.repo.insert_user_quest = boom
    r = client.post("/v1/quests/publish", json=BASE, headers={"Origin": "https://sidequest-pi-snowy.vercel.app"})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    assert r.headers.get("access-control-allow-origin")


def test_llm_safety_blocks_unsafe(client, repo, judge):
    # AI-assisted: Claude Code (Opus 5.5). The judge's safety label can reject a post the rules missed.
    judge.verdict = judge.verdict | {"safety": "unsafe", "safety_reason": "Jumping off a cliff risks death."}
    n = len(repo.inserted)
    r = pub(client, title="Leap at the overlook", hook="A big leap at the overlook for the bold.")
    assert r.status_code == 422 and r.json()["error"]["code"] == "unsafe_content"
    assert "cliff" in r.json()["error"]["message"] and len(repo.inserted) == n


def test_llm_safety_caution_goes_to_review(client, repo, judge):
    judge.verdict = judge.verdict | {"safety": "caution", "safety_reason": "Remote trail after dark."}
    r = pub(client)
    assert r.status_code == 201 and r.json()["status"] == "in_review"
    q = repo.inserted[-1]
    assert q["safety_layers"]["rules"]["label"] == "safe" and q["safety_layers"]["llm"]["label"] == "caution"


def test_rules_block_cliff_jump(client):
    r = pub(client, title="jump over a cliff at night", hook="very dangerous", steps=["find a cliff", "jump"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "unsafe_content"

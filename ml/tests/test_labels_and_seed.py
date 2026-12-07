# AI-assisted: Claude Code; reviewed/modified by Phey.
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from sidequest_ml.data.draft_quests import build_requests, parse_message
from sidequest_ml.data.export_seed import build_sql, lit, xp_for
from sidequest_ml.data.places import Place
from sidequest_ml.data.quest_schema import QuestDraft
from sidequest_ml.data.safety_set import split as safety_split
from sidequest_ml.labeling import agreement_sample, cohen_kappa

GOOD = {"title": "Trail mile, then a treat", "hook": "Walk one mile of the trail, then get something cold.",
        "steps": ["Walk a mile.", "Turn around.", "Get a treat."], "est_minutes": 60, "price_tier": "budget",
        "setting": "outdoor", "group_size": "any", "effort": "low", "category": "outdoors_trails",
        "tags": ["trail"], "needs": ["should be dropped"]}


def test_quest_schema_mirrors_db_limits():
    QuestDraft.model_validate(GOOD)
    for bad in ({"title": "Hi"}, {"hook": "x" * 141}, {"steps": []}, {"steps": ["a"] * 6},
                {"est_minutes": 10}, {"est_minutes": 300}, {"category": "nightclubs"}):
        with pytest.raises(Exception):
            QuestDraft.model_validate(GOOD | bad)


def _msg(payload, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, model="claude-opus-5-5",
                           content=[SimpleNamespace(type="text", text=json.dumps(payload))])


def test_parse_message_validates_and_strips_needs_for_place_quests():
    drafts, rejects = parse_message("p-1", {"source_ref": "osm:node/1", "anywhere": False},
                                    _msg({"quests": [GOOD, GOOD | {"title": "no"}]}))
    assert len(drafts) == 1 and len(rejects) == 1
    assert drafts[0]["needs"] == [] and drafts[0]["place_ref"] == "osm:node/1"
    assert parse_message("p-2", {"source_ref": None, "anywhere": True}, _msg({}, "refusal"))[1][0]["error"] == "refusal"


def test_build_requests_caps_categories_and_keeps_manual_first():
    places = [Place(f"Cafe {i}", "food_drink", 36.0, -78.9, "osm", f"osm:{i}", description="Espresso bar")
              for i in range(50)]
    places.append(Place("Fave", "food_drink", 36.0, -78.9, "manual", "manual:fave"))
    reqs = build_requests(places, per_category_cap=10, anywhere_per_category=1, limit=None)
    place_reqs = [r for r in reqs if not r[2]["anywhere"]]
    assert len(place_reqs) == 10 and place_reqs[0][2]["source_ref"] == "manual:fave"
    assert sum(r[2]["anywhere"] for r in reqs) == 12  # one per category


def test_kappa_and_agreement_sample():
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert abs(cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"])) < 1e-9
    ids = [f"d{i}" for i in range(500)]
    s1 = agreement_sample(ids)
    assert len(s1) == 100 and s1 == agreement_sample(list(reversed(ids)))
    assert len(s1 & agreement_sample(ids + [f"x{i}" for i in range(50)])) > 85  # stable as drafts are added


def test_safety_split_is_stratified():
    items = [{"id": f"s{i}", "label": "unsafe" if i % 4 == 0 else "safe", "text": "", "source": "x"} for i in range(1200)]
    sp = safety_split(items, test_n=300)
    assert len(sp["test"]) == 300
    assert sum(r["label"] == "unsafe" for r in sp["test"]) == 75
    ids = [r["id"] for part in sp.values() for r in part]
    assert len(ids) == len(set(ids)) == 1200


def test_export_sql_escapes_skips_expired_and_unsafe():
    now = datetime(2026, 11, 28, tzinfo=timezone.utc)
    places = [{"name": "Bull McCabe's", "category": "food_drink", "lat": 36.0, "lng": -78.9, "source": "osm",
               "source_ref": "osm:1", "address": None, "description": None, "expires_at": None},
              {"name": "Old concert", "category": "music_nightlife", "lat": 36.0, "lng": -78.9, "source": "duke_events",
               "source_ref": "duke:1", "expires_at": "2026-11-01T00:00:00+00:00"}]
    drafts = {"d1": {"draft_id": "d1", "place_ref": "osm:1", "anywhere": False, "judge": {"score": 4}},
              "d2": {"draft_id": "d2", "place_ref": None, "anywhere": True},
              "d3": {"draft_id": "d3", "place_ref": None, "anywhere": True}}
    q = {k: v for k, v in GOOD.items()}
    labels = {"d1": {"decision": "publish", "safety": "safe", "quest": q},
              "d2": {"decision": "publish", "safety": "caution", "quest": q},
              "d3": {"decision": "reject", "safety": "safe", "quest": q}}
    sql, stats = build_sql(places, labels, drafts, now)
    assert stats == {"places": 1, "quests": 1}
    assert "'Bull McCabe''s'" in sql and "Old concert" not in sql
    assert "on conflict (source_ref) do nothing" in sql
    assert ", 4, 'claude-sonnet-5-5' where not exists (select 1 from public.quests where source = 'catalog'" in sql  # judge score carried into quality_score
    assert lit(None) == "null" and lit(True) == "true"


def test_xp_matches_mockup_examples():
    assert [xp_for(60, "low"), xp_for(90, "medium"), xp_for(150, "medium"), xp_for(15, "low")] == [30, 45, 50, 10]


def test_quests_wrapper_allows_empty_list():
    from sidequest_ml.data.quest_schema import json_schema
    wrapper = json_schema()["properties"]["quests"]
    assert "minItems" not in wrapper and wrapper["type"] == "array"
    drafts, rejects = parse_message("p-9", {"source_ref": "osm:9", "anywhere": False}, _msg({"quests": []}))
    assert drafts == [] and rejects == [{"custom_id": "p-9", "error": "skipped_by_model"}]


def test_worth_drafting_prefilter():
    from sidequest_ml.data.draft_quests import worth_drafting
    assert worth_drafting(Place("Fave", "food_drink", 36.0, -78.9, "manual", "manual:x"))       # manual always
    assert not worth_drafting(Place("Bare", "food_drink", 36.0, -78.9, "osm", "osm:1"))         # nothing known
    assert worth_drafting(Place("Desc", "food_drink", 36.0, -78.9, "osm", "osm:2", description="Wood-fired bagels"))
    assert not worth_drafting(Place("Chain", "food_drink", 36.0, -78.9, "osm", "osm:3", description="x",
                                    tags={"brand": "Starbucks"}))

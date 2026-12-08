# AI-assisted: Claude Code (Opus 5.5) wrote these tests.
import json

from sidequest_ml.generator.e6 import Grounding, distinct2, parse, prompt_places

Q = {"title": "Tacos at La Vaquita", "hook": "Grab al pastor at the little taqueria on Chapel Hill Rd.",
     "steps": ["Go at lunch", "Order al pastor"], "est_minutes": 45, "price_tier": "budget", "setting": "indoor",
     "group_size": "any", "effort": "low", "category": "food_drink", "tags": ["tacos"], "needs": []}


def test_parse_handles_plan_and_chatter():
    text = "<plan>{not json}</plan>\nSure! Here it is:\n" + json.dumps(Q) + "\nEnjoy {:)}"
    assert parse(text)["title"] == Q["title"]
    assert parse("no json here") is None
    assert parse(json.dumps({**Q, "est_minutes": 5})) is None  # schema violation → invalid


def test_prompt_places():
    user = ('Target place:\n{"name": "Mi Perú", "category_hint": "food_drink"}\n\nNearby places you may include as a '
            'second stop:\n{"name": "Alpaca Chicken", "category": "food_drink", "description": ""}\n\nQuests that already exist')
    assert prompt_places(user) == ("Mi Perú", ["Alpaca Chicken"])
    assert prompt_places("Target: Anywhere (no location). Category: books")[0] is None


def test_grounding_flags_unlisted_catalog_place():
    g = Grounding({"Museum of Life and Science", "Golden Belt Arts", "Park"})  # no data files needed (CI)
    other = "Museum of Life and Science"
    q = {**Q, "steps": ["Start here", f"Then walk to {other}"]}
    assert g.ok(q, other, []) and g.ok(q, "Somewhere", [other])
    assert not g.ok(q, "Somewhere", [])


def test_distinct2():
    assert distinct2(["a b c", "a b c"]) == 0.5

# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
import numpy as np

from sidequest_ml.generator.pipeline import to_sql

Q = {"title": "Dig for records at Joe's", "hook": "Flip through crates and leave with one record you've never heard.",
     "steps": ["Go to Joe's", "Dig"], "est_minutes": 60, "price_tier": "budget", "setting": "indoor",
     "group_size": "any", "effort": "low", "category": "music_nightlife", "tags": ["vinyl"], "needs": []}


def test_sql_escapes_and_is_idempotent():
    sql = to_sql([{"quest": Q, "place_ref": "osm:node/1", "quality": 4}], np.zeros((1, 384)), np.ones((1, 32)))
    assert "Joe''s" in sql and "'in_review'" in sql and "'ai'" in sql
    assert "where not exists" in sql and "source_ref = 'osm:node/1'" in sql
    assert sql.startswith("-- AI-assisted") and sql.rstrip().endswith("commit;")


def test_anywhere_has_null_place():
    sql = to_sql([{"quest": Q, "place_ref": None, "quality": 3}], np.zeros((1, 384)), None)
    assert ", true, null, 60," in sql and ", null where not exists" in sql

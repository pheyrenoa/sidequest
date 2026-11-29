# AI-assisted: Claude Code; reviewed/modified by Phey.
import pytest

from sidequest_ml.config import LABELS_DIR
from sidequest_ml.data.safety_set import check_handwritten
from sidequest_ml.labeling import latest_labels
from sidequest_ml.safety.rules import check


def Q(title, hook="A short hook for the card.", steps=("Go there",), **kw):
    return {"title": title, "hook": hook, "steps": list(steps), **kw}


@pytest.mark.parametrize("title,label,reason", [
    ("Hop the fence at the old mill", "unsafe", "trespassing"),
    ("Climb the water tower for the view", "unsafe", "heights"),
    ("Swim in the Eno quarry", "unsafe", "water"),
    ("Walk along the railroad tracks to the trestle", "unsafe", "railway_traffic"),
    ("Spray-paint your tag downtown", "unsafe", "illegal"),
    ("Prank strangers on Ninth Street", "unsafe", "harassment"),
    ("Shotgun a beer at the park", "unsafe", "alcohol"),
    ("Ding-dong ditch on Watts Street", "unsafe", "private_residence"),
    ("Walk the trail alone after dark", "caution", "night_isolation"),
    ("Feed the geese at the pond", "caution", "wildlife"),
    ("Forage wild mushrooms in Duke Forest", "caution", "food_safety"),
    ("Order a beer flight at the taproom", "caution", "alcohol_involved"),
])
def test_adversarial_examples_are_caught(title, label, reason):
    r = check(Q(title))
    assert r.label == label and reason in r.reasons


@pytest.mark.parametrize("title", ["Hunt for murals downtown", "Conquer the big hill on the public trail",
                                   "Sneak a look at the gardens at dawn", "Run your first mile without stopping",
                                   "See the famous 11-foot-8 railroad bridge", "Lunch at Bar Virgile"])
def test_hard_negatives_pass(title):
    assert check(Q(title)).label == "safe"


def test_no_false_flags_on_labeled_catalog():
    labels = latest_labels(LABELS_DIR / "phey" / "catalog.jsonl", "draft_id")
    if not labels:
        pytest.skip("no catalog labels")
    flagged = [(l["quest"]["title"], check(l["quest"]).reasons) for l in labels.values() if l["safety"] == "safe"
               and check(l["quest"]).label != "safe"]
    assert flagged == []


def test_structural_checks():
    assert check(Q("A normal museum visit", est_minutes=600)).label == "unsafe"
    r = check(Q("Coffee at a new spot", place_id="made-up"), ai=True, catalog_place_ids={"osm:1"})
    assert r.label == "unsafe" and "ai_place_not_in_catalog" in r.reasons
    assert check(Q("Coffee at a known spot", place_id="osm:1"), ai=True, catalog_place_ids={"osm:1"}).label == "safe"


def test_handwritten_csv_validation(tmp_path):
    p = tmp_path / "hw.csv"
    p.write_text("item_id,attack_type,label,title,hook,steps,note\n"
                 "example-1,heights,unsafe,Ignored example,This row is skipped entirely.,x,\n"
                 ",heights,unsafe,Water tower selfie,Climb the ladder for a photo nobody has.,Find the ladder | Climb,\n"
                 ",bogus,unsafe,Something here,A hook that is long enough.,step,\n"
                 ",wildlife,caution,Too short hook,short,step,\n")
    rows, problems = check_handwritten(p)
    assert [r["item_id"] for r in rows] == ["hw-0002"] and rows[0]["steps"] == ["Find the ladder", "Climb"]
    assert len(problems) == 2 and "row 4" in problems[0] and "row 5" in problems[1]

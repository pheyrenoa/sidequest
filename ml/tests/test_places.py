# AI-assisted: Claude Code; reviewed/modified by Phey.
from sidequest_ml.data.dedup import dedup, same_place
from sidequest_ml.data.durham_open_data import parse_trails
from sidequest_ml.data.osm import parse
from sidequest_ml.data.places import Place, haversine_m, ring_centroid
from sidequest_ml.taxonomy import CATEGORIES, osm_category, overpass_selectors


def P(name, lat, lng, source="osm", cat="history", ref=None):
    return Place(name=name, category=cat, lat=lat, lng=lng, source=source, source_ref=ref or f"{source}:{name}:{lat}")


def test_haversine_one_degree_lat():
    assert abs(haversine_m(36.0, -78.9, 37.0, -78.9) - 111_195) < 200


def test_ring_centroid_square():
    lat, lng = ring_centroid([[0, 0], [2, 0], [2, 2], [0, 2]])
    assert abs(lat - 1) < 1e-9 and abs(lng - 1) < 1e-9


def test_osm_category_rules():
    assert osm_category({"tourism": "artwork"}) == "art_murals"
    assert osm_category({"historic": "memorial"}) == "history"
    assert osm_category({"amenity": "bench"}) is None
    assert all(c in CATEGORIES for *_, c in __import__("sidequest_ml.taxonomy", fromlist=["x"]).OSM_RULES)
    assert '["historic"]' in overpass_selectors()


def test_osm_parse_skips_unnamed_and_out_of_box():
    payload = {"elements": [
        {"type": "node", "id": 1, "lat": 36.0, "lon": -78.9, "tags": {"tourism": "artwork", "name": "Globe"}},
        {"type": "node", "id": 2, "lat": 36.0, "lon": -78.9, "tags": {"tourism": "artwork"}},
        {"type": "way", "id": 3, "center": {"lat": 40.0, "lon": -78.9}, "tags": {"amenity": "cafe", "name": "Far"}},
        {"type": "way", "id": 4, "center": {"lat": 36.01, "lon": -78.91}, "tags": {"amenity": "cafe", "name": "Near"}},
    ]}
    out = parse(payload)
    assert [p.source_ref for p in out] == ["osm:node/1", "osm:way/4"]


def test_same_place_name_and_distance():
    a = P("Durham Central Park", 36.00067, -78.90078, "durham_open_data", "outdoors_trails")
    b = P("Central Park", 36.00107, -78.90207, "osm", "outdoors_trails")  # ~120 m apart, both parks
    assert same_place(a, b)
    c = P("Ninth Street Bakery", 36.0, -78.9, cat="food_drink")
    d = P("Ninth Street Bakery", 36.01, -78.9, cat="food_drink")  # 1.1 km: a different branch
    assert not same_place(c, d)
    e = P("Cocoa Cinnamon", 36.0, -78.9, cat="food_drink")
    f = P("Bull McCabe's", 36.0001, -78.9, cat="food_drink")
    assert not same_place(e, f)


def test_dedup_keeps_highest_priority_source_and_merges_fields():
    manual = P("Duke Gardens", 36.00256, -78.93326, "manual", "outdoors_trails", "manual:duke-gardens")
    osm = P("Sarah P. Duke Gardens", 36.00256, -78.93330, "osm", "outdoors_trails", "osm:way/1")
    osm.address = "420 Anderson St"
    kept, merged = dedup([osm, manual])
    assert merged == 1 and len(kept) == 1
    assert kept[0].source == "manual" and kept[0].address == "420 Anderson St"
    assert kept[0].tags["merged_refs"] == ["osm:way/1"]


def test_dedup_never_merges_two_events_at_one_venue():
    a = P("Jazz concert", 36.0, -78.9, "duke_events", ref="duke:1")
    b = P("Jazz concert", 36.0, -78.9, "duke_events", ref="duke:2")
    kept, merged = dedup([a, b])
    assert len(kept) == 2 and merged == 0


def test_parse_trails_groups_segments_and_skips_proposed():
    def seg(name, status, path, length=0.5):
        return {"attributes": {"NAME": name, "STATUS": status, "LENGTH": length, "TRAILTYPE": "Multi Use Path",
                               "SURFTYPE": "Asphalt", "SYSTEMNAME": None}, "geometry": {"paths": [path]}}
    feats = [seg("A Trail", "Existing", [[-78.90, 36.00], [-78.90, 36.01]]),
             seg("A Trail", "Existing", [[-78.90, 36.01], [-78.90, 36.02]]),
             seg("B Trail", "Proposed", [[-78.9, 36.0], [-78.9, 36.1]])]
    out = parse_trails(feats)
    assert [p.name for p in out] == ["A Trail"]
    assert "about 1.0 mi mapped" in out[0].description

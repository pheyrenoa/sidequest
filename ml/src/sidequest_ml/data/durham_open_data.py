# AI-assisted: Claude Code; reviewed/modified by Phey.
"""City of Durham Open Data (ArcGIS REST): parks, landmarks/points of interest, trails."""
from __future__ import annotations

import json
from collections import defaultdict

import requests

from ..config import DURHAM_BBOX, RAW_DIR, USER_AGENT
from ..taxonomy import DURHAM_FACTYPE
from .places import Place, in_bbox, ring_centroid

PARKS = "https://services2.arcgis.com/G5vR3cOjh6g2Ed8E/arcgis/rest/services/ParksOther/FeatureServer/2"
LANDMARKS = "https://webgis2.durhamnc.gov/server/rest/services/PublicServices/Community/MapServer/4"
TRAILS = "https://services2.arcgis.com/G5vR3cOjh6g2Ed8E/arcgis/rest/services/ParksOther/FeatureServer/0"


def query_all(layer_url: str, where: str = "1=1", page: int = 1000) -> list[dict]:
    """Page through an ArcGIS layer, returning features in WGS84."""
    feats, offset = [], 0
    while True:
        resp = requests.get(f"{layer_url}/query", headers={"User-Agent": USER_AGENT}, timeout=60, params={
            "where": where, "outFields": "*", "returnGeometry": "true", "outSR": 4326,
            "resultOffset": offset, "resultRecordCount": page, "f": "json"})
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"{layer_url}: {data['error']}")
        batch = data.get("features", [])
        feats.extend(batch)
        if not batch or not data.get("exceededTransferLimit"):
            return feats
        offset += len(batch)


def _cached(name: str, url: str, where: str = "1=1", cache: bool = True) -> list[dict]:
    raw = RAW_DIR / f"durham_{name}.json"
    if cache and raw.exists():
        return json.loads(raw.read_text())
    feats = query_all(url, where)
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps(feats))
    return feats


AMENITY_FIELDS = ("RESTROOM", "PICNICTABLES", "SHELTER", "PLAYGROUND", "SWINGS", "POOL", "GRILL")


def parse_parks(feats: list[dict]) -> list[Place]:
    out = []
    for f in feats:
        a, geom = f["attributes"], f.get("geometry") or {}
        rings = geom.get("rings")
        if not a.get("NAME") or not rings:
            continue
        lat, lng = ring_centroid(max(rings, key=len))
        if not in_bbox(lat, lng, DURHAM_BBOX):
            continue
        has = [k.lower() for k in AMENITY_FIELDS if a.get(k) == "Yes"]
        acres = a.get("PARKACRES")
        desc = ", ".join(filter(None, [f"{a.get('PROPTYPE')} property" if a.get("PROPTYPE") else None,
                                        f"{acres:.1f} acres" if acres else None,
                                        ("has " + ", ".join(has)) if has else None]))
        out.append(Place(name=a["NAME"].strip(), category="outdoors_trails", lat=lat, lng=lng,
                         source="durham_open_data", source_ref=f"durham:parks/{a.get('FACILITYID') or a['OBJECTID']}",
                         address=a.get("FULLADDR") or None, description=desc or None,
                         tags={"url": a.get("PARKURL")} if a.get("PARKURL") else {}))
    return out


def parse_landmarks(feats: list[dict]) -> list[Place]:
    out = []
    for f in feats:
        a, g = f["attributes"], f.get("geometry") or {}
        cat = DURHAM_FACTYPE.get(a.get("FACTYPE"))
        if not (a.get("NAME") and cat and "x" in g):
            continue
        lat, lng = g["y"], g["x"]
        if not in_bbox(lat, lng, DURHAM_BBOX):
            continue
        out.append(Place(name=a["NAME"].strip(), category=cat, lat=lat, lng=lng,
                         source="durham_open_data", source_ref=f"durham:landmarks/{a['OBJECTID']}",
                         address=a.get("FULLADDR") or None,
                         description=(a.get("FACTYPE") + (f"; {a['COMMENTS'].strip()}" if (a.get("COMMENTS") or "").strip() else "")),
                         tags={"url": a.get("AGENCYURL")} if a.get("AGENCYURL") else {}))
    return out


def parse_trails(feats: list[dict]) -> list[Place]:
    """Trails come as many polyline segments; group by trail name, keep existing ones, and
    anchor the place at the vertex closest to the trail's overall midpoint."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for f in feats:
        a = f["attributes"]
        if a.get("NAME") and (a.get("STATUS") or "").lower() == "existing" and (f.get("geometry") or {}).get("paths"):
            groups[a["NAME"].strip()].append(f)
    out = []
    for name, segs in groups.items():
        pts = [p for s in segs for path in s["geometry"]["paths"] for p in path]
        mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        x, y = min(pts, key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)
        if not in_bbox(y, x, DURHAM_BBOX):
            continue
        miles = sum(s["attributes"].get("LENGTH") or 0 for s in segs)
        a0 = segs[0]["attributes"]
        desc = ", ".join(filter(None, [a0.get("TRAILTYPE"), a0.get("SURFTYPE") and f"{a0['SURFTYPE'].lower()} surface",
                                        f"about {miles:.1f} mi mapped" if miles else None]))
        out.append(Place(name=name, category="outdoors_trails", lat=y, lng=x, source="durham_open_data",
                         source_ref=f"durham:trails/{name.lower().replace(' ', '-')}", description=desc or None,
                         tags={"system": a0.get("SYSTEMNAME")} if a0.get("SYSTEMNAME") else {}))
    return out


def scrape(cache: bool = True) -> list[Place]:
    return (parse_parks(_cached("parks", PARKS, cache=cache))
            + parse_landmarks(_cached("landmarks", LANDMARKS, cache=cache))
            + parse_trails(_cached("trails", TRAILS, "STATUS='Existing'", cache=cache)))

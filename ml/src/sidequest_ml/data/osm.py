# AI-assisted: Claude Code; reviewed/modified by Phey.
"""OpenStreetMap places in Durham via the Overpass API (data © OSM contributors, ODbL)."""
from __future__ import annotations

import json
import time

import requests

from ..config import DURHAM_BBOX, RAW_DIR, USER_AGENT
from ..taxonomy import osm_category, overpass_selectors
from .places import Place, in_bbox

OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def build_query(bbox: tuple[float, float, float, float] = DURHAM_BBOX, timeout: int = 180) -> str:
    s, w, n, e = bbox
    box = f"({s},{w},{n},{e})"
    # Named features only: an unnamed sculpture or bench can't anchor a quest.
    parts = [f'nwr{sel}["name"]{box};' for sel in overpass_selectors()]
    return f"[out:json][timeout:{timeout}];(\n" + "\n".join(parts) + "\n);out center tags;"


def fetch(query: str, retries: int = 3) -> dict:
    for attempt in range(retries):
        resp = requests.post(OVERPASS_URL, data={"data": query},
                             headers={"User-Agent": USER_AGENT}, timeout=240)
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code in (429, 502, 503, 504) and attempt < retries - 1:
            time.sleep(30 * (attempt + 1))
            continue
        resp.raise_for_status()
    raise RuntimeError("unreachable")


def _address(tags: dict) -> str | None:
    num, street = tags.get("addr:housenumber"), tags.get("addr:street")
    if street:
        return f"{num} {street}" if num else street
    return None


def _description(tags: dict) -> str | None:
    bits = [tags.get("description"), tags.get("artwork_type") and f"artwork: {tags['artwork_type']}",
            tags.get("cuisine") and f"cuisine: {tags['cuisine'].replace(';', ', ')}",
            tags.get("artist_name") and f"by {tags['artist_name']}",
            tags.get("start_date") and f"since {tags['start_date']}",
            tags.get("inscription")]
    text = "; ".join(b for b in bits if b)
    return text[:500] or None


KEEP_TAGS = ("amenity", "brand", "leisure", "tourism", "historic", "shop", "craft", "cuisine", "artwork_type",
             "opening_hours", "website", "fee", "wheelchair", "outdoor_seating", "artist_name")


def parse(payload: dict, bbox=DURHAM_BBOX) -> list[Place]:
    out: list[Place] = []
    for el in payload.get("elements", []):
        tags = el.get("tags", {})
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lng = el.get("lon") or el.get("center", {}).get("lon")
        cat = osm_category(tags)
        if not (tags.get("name") and lat and lng and cat) or not in_bbox(lat, lng, bbox):
            continue
        out.append(Place(
            name=tags["name"].strip(), category=cat, lat=float(lat), lng=float(lng),
            source="osm", source_ref=f"osm:{el['type']}/{el['id']}",
            address=_address(tags), description=_description(tags),
            tags={k: tags[k] for k in KEEP_TAGS if k in tags},
        ))
    return out


def scrape(bbox=DURHAM_BBOX, cache: bool = True) -> list[Place]:
    raw = RAW_DIR / "osm_durham.json"
    if cache and raw.exists():
        payload = json.loads(raw.read_text())
    else:
        payload = fetch(build_query(bbox))
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps(payload))
    return parse(payload, bbox)


def named_features(bbox: tuple[float, float, float, float]) -> list[dict]:
    """Every named node/way in a small box (used to geocode Duke venue names)."""
    s, w, n, e = bbox
    q = f'[out:json][timeout:90];(nwr["name"]["building"]({s},{w},{n},{e});' \
        f'nwr["name"]["amenity"]({s},{w},{n},{e});nwr["name"]["leisure"]({s},{w},{n},{e});' \
        f'nwr["name"]["tourism"]({s},{w},{n},{e}););out center tags;'
    raw = RAW_DIR / "osm_duke_named.json"
    if raw.exists():
        payload = json.loads(raw.read_text())
    else:
        payload = fetch(q)
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps(payload))
    feats = []
    for el in payload.get("elements", []):
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lng = el.get("lon") or el.get("center", {}).get("lon")
        if lat and lng:
            feats.append({"name": el["tags"]["name"], "lat": lat, "lng": lng})
    return feats

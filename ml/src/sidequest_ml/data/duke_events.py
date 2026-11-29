# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Duke public calendar events (calendar.duke.edu JSON feed) → time-bound places.

The feed gives a venue *name* (e.g. "Nasher Museum of Art") but no coordinates, so venues
are geocoded by fuzzy-matching against named OSM features on Duke's campus. Events whose
venue can't be matched are dropped and counted (reported in DATASET.md)."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone

import requests
from rapidfuzz import fuzz, process

from ..config import DUKE_BBOX, RAW_DIR, USER_AGENT
from ..taxonomy import DUKE_EVENT_CATEGORIES
from . import osm
from .places import Place

FEED = "https://calendar.duke.edu/events/index.json"
# Talks, trainings, clinical and online events don't make good public quests.
SKIP_CATEGORIES = {"Religious/Spiritual", "Lecture/Talk", "Lectures/Conferences", "Academic Calendar Dates",
                   "Meeting", "Panel/Seminar/Colloquium", "Research", "Training", "Conference/Symposium",
                   "Workshop/Short Course", "Information Session", "Webcast", "Medicine"}
VIRTUAL = re.compile(r"\b(online|virtual|zoom|webinar|teams)\b", re.I)


def fetch(future_days: int = 30, cache: bool = True) -> list[dict]:
    raw = RAW_DIR / "duke_events.json"
    if cache and raw.exists():
        return json.loads(raw.read_text())
    # The feed times out (504) on long windows; step the window down until it answers.
    for days in (future_days, 14, 7):
        resp = requests.get(FEED, params={"future_days": days}, headers={"User-Agent": USER_AGENT}, timeout=90)
        if resp.status_code != 504:
            break
    resp.raise_for_status()
    events = [e["event"] for e in resp.json().get("events", [])]
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps(events))
    return events


def _categories(ev: dict) -> list[str]:
    cats = (ev.get("categories") or {}).get("category") or []
    return [c.get("value") for c in cats if c.get("value")]


def _utc(stamp: dict | None) -> str | None:
    if not stamp or not stamp.get("utcdate"):
        return None
    return datetime.strptime(stamp["utcdate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).isoformat()


def _clean(text: str | None, limit: int = 400) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def parse(events: list[dict], gazetteer: list[dict], min_score: int = 88) -> tuple[list[Place], dict]:
    names = [g["name"] for g in gazetteer]
    stats = {"events": len(events), "skipped_category": 0, "no_venue": 0, "unmatched_venue": 0, "kept": 0,
             "unmatched_examples": []}
    out, seen = [], set()
    for ev in events:
        cats = _categories(ev)
        # "Arts" is a catch-all on the Duke calendar; prefer a more specific tag (e.g. Concert/Music).
        mapped = sorted((DUKE_EVENT_CATEGORIES[c] for c in cats if c in DUKE_EVENT_CATEGORIES),
                        key=lambda m: m == "art_murals" and "Arts" in cats)
        if not mapped or SKIP_CATEGORIES.intersection(cats):
            stats["skipped_category"] += 1
            continue
        venue = ((ev.get("location") or {}).get("address") or "").strip()
        if not venue or venue.lower() == "none" or VIRTUAL.search(venue):
            stats["no_venue"] += 1
            continue
        match = process.extractOne(venue, names, scorer=fuzz.token_set_ratio) if names else None
        if not match or match[1] < min_score:
            stats["unmatched_venue"] += 1
            if len(stats["unmatched_examples"]) < 15:
                stats["unmatched_examples"].append(venue)
            continue
        g = gazetteer[match[2]]
        key = ev.get("guid") or ev.get("id")
        if key in seen:  # recurring events repeat the guid; keep the first occurrence
            continue
        seen.add(key)
        start = (ev.get("start") or {}).get("longdate", "")
        out.append(Place(
            name=_clean(ev.get("summary"), 120), category=mapped[0], lat=g["lat"], lng=g["lng"],
            source="duke_events", source_ref=f"duke:{key}", address=f"{venue}, Duke University",
            description=_clean(f"{start} at {venue}. {ev.get('description') or ''}"),
            expires_at=_utc(ev.get("end")) or _utc(ev.get("start")),
            tags={"venue": venue, "categories": cats, "link": ev.get("link"), "cost": ev.get("cost")},
        ))
        stats["kept"] += 1
    return out, stats


def scrape(cache: bool = True) -> tuple[list[Place], dict]:
    return parse(fetch(cache=cache), osm.named_features(DUKE_BBOX))

# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Deduplicate places across sources: same place = similar name AND within 50 m.

When two records match, the one from the higher-priority source wins (manual > Durham open
data > OSM > Duke events) and missing fields are filled from the loser."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from .places import SOURCE_PRIORITY, Place, haversine_m

_STOP = re.compile(r"\b(the|of|and|at|park|trail|greenway|durham|nc)\b")


def norm_name(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and "))
    return re.sub(r"\s+", " ", s).strip()


# Big features (parks, gardens, multi-building complexes) get a wider radius, because one
# source maps a centroid and another an entrance node.
WIDE_RADIUS_M = 250.0


def same_place(a: Place, b: Place, radius_m: float = 50.0, min_ratio: int = 85) -> bool:
    d = haversine_m(a.lat, a.lng, b.lat, b.lng)
    na, nb = norm_name(a.name), norm_name(b.name)
    if na == nb and d <= WIDE_RADIUS_M:  # same name split into several polygons/segments
        return True
    wide = a.category == b.category == "outdoors_trails"
    if d > (WIDE_RADIUS_M if wide else radius_m):
        return False
    if fuzz.token_set_ratio(na, nb) >= min_ratio:
        return True
    # "Durham Central Park" vs "Central Park": compare with generic words removed.
    sa, sb = _STOP.sub("", na).strip(), _STOP.sub("", nb).strip()
    return bool(sa and sb) and fuzz.ratio(sa, sb) >= 90


def _merge(keep: Place, drop: Place) -> Place:
    for f in ("address", "description", "expires_at"):
        if not getattr(keep, f) and getattr(drop, f):
            setattr(keep, f, getattr(drop, f))
    keep.tags = {**drop.tags, **keep.tags, "merged_refs": keep.tags.get("merged_refs", []) + [drop.source_ref]}
    return keep


def dedup(places: list[Place], radius_m: float = 50.0) -> tuple[list[Place], int]:
    """Greedy dedup with a coarse grid so it stays ~linear on a few thousand places.
    Duke events are never merged with each other (two events can share a venue)."""
    ordered = sorted(places, key=lambda p: (SOURCE_PRIORITY.get(p.source, 9), p.source_ref))
    cell = 0.003  # ~330 m in lat (> WIDE_RADIUS_M); neighbours searched in a 3x3 block
    grid: dict[tuple[int, int], list[Place]] = {}
    kept: list[Place] = []
    merged = 0
    for p in ordered:
        gx, gy = int(p.lat / cell), int(p.lng / cell)
        hit = None
        if p.source != "duke_events":
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for q in grid.get((gx + dx, gy + dy), []):
                        if q.source != "duke_events" and same_place(q, p, radius_m):
                            hit = q
                            break
                    if hit:
                        break
                if hit:
                    break
        if hit:
            _merge(hit, p)
            merged += 1
        else:
            kept.append(p)
            grid.setdefault((gx, gy), []).append(p)
    return kept, merged

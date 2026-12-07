# AI-assisted: Claude Code; reviewed/modified by Phey.
"""The Place record every scraper emits, plus geo helpers and JSONL I/O."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

SOURCE_PRIORITY = {"manual": 0, "durham_open_data": 1, "osm": 2, "duke_events": 3, "user": 4}


@dataclass
class Place:
    name: str
    category: str              # a taxonomy.CATEGORIES key
    lat: float
    lng: float
    source: str                # osm | durham_open_data | duke_events | manual
    source_ref: str            # unique per source, e.g. "osm:node/123"
    address: str | None = None
    description: str | None = None
    expires_at: str | None = None   # ISO timestamp, time-bound places (Duke events)
    tags: dict = field(default_factory=dict)   # raw source attributes kept for drafting

    def to_dict(self) -> dict:
        return asdict(self)


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def in_bbox(lat: float, lng: float, bbox: tuple[float, float, float, float]) -> bool:
    s, w, n, e = bbox
    return s <= lat <= n and w <= lng <= e


def ring_centroid(ring: list[list[float]]) -> tuple[float, float]:
    """Area-weighted centroid of a polygon ring given as [[x, y], ...]. Returns (lat, lng)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(a) < 1e-12:  # degenerate: fall back to the vertex mean
        xs, ys = zip(*ring)
        return sum(ys) / len(ys), sum(xs) / len(xs)
    a *= 0.5
    return cy / (6 * a), cx / (6 * a)


def write_jsonl(path: Path, rows: Iterable[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def load_places(path: Path) -> list[Place]:
    return [Place(**r) for r in read_jsonl(path)]

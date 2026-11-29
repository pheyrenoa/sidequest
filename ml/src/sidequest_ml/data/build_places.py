# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Build the Durham place catalog: scrape all sources → dedup → data/processed/places.jsonl.

    python -m sidequest_ml.data.build_places            # uses cached raw responses if present
    python -m sidequest_ml.data.build_places --refresh  # re-download everything
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter

from ..config import MANUAL_PLACES_CSV, PROCESSED_DIR, ensure_dirs
from ..taxonomy import CATEGORIES
from . import duke_events, durham_open_data, osm
from .dedup import dedup
from .places import Place, write_jsonl


def load_manual(path=MANUAL_PLACES_CSV) -> list[Place]:
    """Hand-curated "local favorite" entries (blueprint target: ~100). Columns:
    slug,name,category,lat,lng,address,description"""
    if not path.exists():
        return []
    out = []
    with path.open() as f:
        for row in csv.DictReader(r for r in f if not r.startswith("#")):
            if row["category"] not in CATEGORIES:
                raise ValueError(f"manual place {row['slug']}: unknown category {row['category']}")
            out.append(Place(name=row["name"], category=row["category"], lat=float(row["lat"]), lng=float(row["lng"]),
                             source="manual", source_ref=f"manual:{row['slug']}",
                             address=row.get("address") or None, description=row.get("description") or None))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="ignore cached raw responses")
    ap.add_argument("--skip-duke", action="store_true")
    args = ap.parse_args()
    ensure_dirs()
    cache = not args.refresh

    sources: dict[str, list[Place]] = {"manual": load_manual(), "osm": osm.scrape(cache=cache),
                                       "durham_open_data": durham_open_data.scrape(cache=cache)}
    duke_stats = {}
    if not args.skip_duke:
        sources["duke_events"], duke_stats = duke_events.scrape(cache=cache)

    all_places = [p for ps in sources.values() for p in ps]
    places, merged = dedup(all_places)
    n = write_jsonl(PROCESSED_DIR / "places.jsonl", (p.to_dict() for p in places))

    stats = {
        "raw_counts": {k: len(v) for k, v in sources.items()},
        "merged_duplicates": merged,
        "final_count": n,
        "by_source": Counter(p.source for p in places),
        "by_category": Counter(p.category for p in places),
        "duke_events": duke_stats,
    }
    (PROCESSED_DIR / "places_stats.json").write_text(json.dumps(stats, indent=2, default=dict))
    print(json.dumps(stats, indent=2, default=dict))


if __name__ == "__main__":
    main()

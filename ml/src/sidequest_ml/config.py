# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Shared paths and constants for the data pipeline."""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"            # gitignored: scraper responses, Yelp dump
PROCESSED_DIR = DATA_DIR / "processed"  # gitignored: places.jsonl, drafts, splits
LABELS_DIR = DATA_DIR / "labels"      # committed: human labels (the original dataset)
SEED_DIR = REPO_ROOT / "supabase" / "seed"
MANUAL_PLACES_CSV = REPO_ROOT / "ml" / "data" / "manual_places.csv"

# Durham city bounding box (south, west, north, east). Covers downtown, Duke, NCCU,
# Ninth Street, Golden Belt, the American Tobacco Trail's northern half and Eno River parks.
DURHAM_BBOX = (35.866, -79.007, 36.137, -78.756)
# Duke campus box, used to geocode Duke calendar venues against named OSM features.
DUKE_BBOX = (35.990, -78.960, 36.015, -78.900)

USER_AGENT = "sidequest-course-project/0.1 (CS 372 Duke; academic use)"


def ensure_dirs() -> None:
    for d in (RAW_DIR, PROCESSED_DIR, LABELS_DIR):
        d.mkdir(parents=True, exist_ok=True)

# AI-assisted: Claude Code; reviewed/modified by Phey.
"""The 12-category Sidequest taxonomy (matches the onboarding interests, S03) and
source-tag → category mapping. The mapping table is mirrored in docs/DATASET.md."""
from __future__ import annotations

CATEGORIES: dict[str, str] = {
    "food_drink": "Food & drink",
    "outdoors_trails": "Outdoors & trails",
    "art_murals": "Art & murals",
    "history": "History",
    "music_nightlife": "Music & nightlife",
    "thrift_shopping": "Thrift & shopping",
    "books": "Books",
    "fitness": "Fitness",
    "photography": "Photography",
    "hidden_gems": "Hidden gems",
    "games_puzzles": "Games & puzzles",
    "campus_life": "Campus life",
}

# (OSM key, value) → category. "*" matches any value for that key. First match wins,
# so more specific rules come first.
OSM_RULES: list[tuple[str, str, str]] = [
    ("tourism", "artwork", "art_murals"),
    ("tourism", "gallery", "art_murals"),
    ("amenity", "arts_centre", "art_murals"),
    ("shop", "art", "art_murals"),
    ("shop", "craft", "art_murals"),
    ("tourism", "museum", "history"),
    ("historic", "*", "history"),
    ("tourism", "viewpoint", "photography"),
    ("tourism", "attraction", "hidden_gems"),
    ("amenity", "fountain", "hidden_gems"),
    ("leisure", "garden", "outdoors_trails"),
    ("leisure", "park", "outdoors_trails"),
    ("leisure", "nature_reserve", "outdoors_trails"),
    ("tourism", "picnic_site", "outdoors_trails"),
    ("leisure", "disc_golf_course", "fitness"),
    ("leisure", "fitness_centre", "fitness"),
    ("leisure", "sports_centre", "fitness"),
    ("leisure", "climbing", "fitness"),
    ("leisure", "swimming_pool", "fitness"),
    ("leisure", "escape_game", "games_puzzles"),
    ("leisure", "amusement_arcade", "games_puzzles"),
    ("leisure", "bowling_alley", "games_puzzles"),
    ("leisure", "miniature_golf", "games_puzzles"),
    ("shop", "games", "games_puzzles"),
    ("shop", "books", "books"),
    ("amenity", "library", "books"),
    ("shop", "second_hand", "thrift_shopping"),
    ("shop", "charity", "thrift_shopping"),
    ("shop", "music", "thrift_shopping"),
    ("amenity", "marketplace", "thrift_shopping"),
    ("amenity", "theatre", "music_nightlife"),
    ("amenity", "cinema", "music_nightlife"),
    ("amenity", "music_venue", "music_nightlife"),
    ("amenity", "nightclub", "music_nightlife"),
    ("amenity", "bar", "music_nightlife"),
    ("amenity", "pub", "music_nightlife"),
    ("craft", "brewery", "food_drink"),
    ("amenity", "cafe", "food_drink"),
    ("amenity", "ice_cream", "food_drink"),
    ("shop", "bakery", "food_drink"),
    ("amenity", "food_court", "food_drink"),
    ("amenity", "restaurant", "food_drink"),
]

# Overpass selectors derived from the rules (one per distinct key/value).
def overpass_selectors() -> list[str]:
    out, seen = [], set()
    for key, val, _ in OSM_RULES:
        sel = f'["{key}"]' if val == "*" else f'["{key}"="{val}"]'
        if sel not in seen:
            seen.add(sel)
            out.append(sel)
    return out


def osm_category(tags: dict[str, str]) -> str | None:
    for key, val, cat in OSM_RULES:
        if key in tags and (val == "*" or tags[key] == val):
            return cat
    return None


# City of Durham "Landmarks and Points of Interest" FACTYPE → category (None = skip).
DURHAM_FACTYPE: dict[str, str | None] = {
    "Library": "books",
    "Historic Site / Point of Interest": "history",
    "Cemetery": None,  # ~260 mostly small family plots; not good quest venues
    "Sports Arena / Stadium": "fitness",
    "Visitor / Information Center": "hidden_gems",
    "House of Worship": None,  # not a quest venue for a general audience
}

# Duke calendar category values → Sidequest category.
DUKE_EVENT_CATEGORIES: dict[str, str] = {
    "Arts": "art_murals",
    "Exhibit": "art_murals",
    "Exhibition": "art_murals",
    "Film": "music_nightlife",
    "Music": "music_nightlife",
    "Concert/Music": "music_nightlife",
    "Performance": "music_nightlife",
    "Theater": "music_nightlife",
    "Dance": "music_nightlife",
    "Outdoors": "outdoors_trails",
    "Nature": "outdoors_trails",
    "Sports": "fitness",
    "Athletics": "fitness",
    "Recreation": "fitness",
    "Wellness": "fitness",
    "History": "history",
    "Tour": "campus_life",
    "Student Life": "campus_life",
    "Social": "campus_life",
    "Food": "food_drink",
    # Category names actually used by calendar.duke.edu (checked Nov 2026):
    "Visual and Creative Arts": "art_murals",
    "Movie/Film": "music_nightlife",
    "Festival/Fair": "campus_life",
    "Open House": "campus_life",
    "University Events": "campus_life",
    "Student": "campus_life",
}

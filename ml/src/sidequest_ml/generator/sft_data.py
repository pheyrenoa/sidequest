# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""D4: instruction examples for the generator's LoRA SFT (APP_BLUEPRINT.md §12.1 D4, §12.4).

Each example is one chat: system rules → user context → assistant answer (one quest as JSON).
The context is what the production worker gives the model:
  * target place facts (or "Anywhere" + a category),
  * up to 4 neighbor places (600 m, dense MiniLM order; `retrieve_neighbors`),
  * existing quests: the *other* quests at the same place plus the top-8 most similar quests city-wide
    ("already exists, don't repeat"),
  * 2 style examples: the most similar author-published quests (never the target itself).

Targets ("positives"):
  * the author's published catalog quests (with the author's edits), and
  * Claude Haiku 5.5 drafts (data/processed/sft_drafts.jsonl) the judge scored ≥ 4 and did not flag as gimmick or
    ungrounded (distillation; owner decision 2026-12-07).

Split by place, never by example: all targets are split 90/10 into train/val by place. The test set has no
targets: it is the prompts for `--test-places` held-out places (never a target, neighbor-only at most) plus one
Anywhere prompt per category, which is what E6 generates for (its metrics need no reference answer).
(Changed 2026-12-07: Haiku distillation yielded only 17 usable drafts, because most places have too little info to
ground a quest, so the author's quests are used for training instead of testing.)
Each training target appears `--augment` times with the context order shuffled and existing quests subsampled.

    python -m sidequest_ml.generator.sft_data        # → data/processed/sft/{train,val,test}.jsonl + stats.json"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter

import numpy as np

from ..config import LABELS_DIR, PROCESSED_DIR
from ..data.draft_quests import _place_facts
from ..data.places import load_places, read_jsonl, write_jsonl
from ..labeling import latest_labels
from ..retrieval.hybrid import place_text, retrieve_neighbors
from ..taxonomy import CATEGORIES

OUT_DIR = PROCESSED_DIR / "sft"
QUEST_FIELDS = ("title", "hook", "steps", "est_minutes", "price_tier", "setting", "group_size", "effort",
                "category", "tags", "needs")
SYSTEM = """You write sidequests for Sidequest, an app that gets people in Durham, NC out of their routine and into
experiences they'd tell a friend about. Write ONE new quest as JSON with the fields title, hook, steps,
est_minutes, price_tier, setting, group_size, effort, category, tags, needs.
Rules: use only facts given in the context (never invent menus, workshops, events, prices or hours); you may name
only the target place and the listed nearby places; do the thing the place is known for; no gimmicks (scavenger
lists, ratings, counting things); don't repeat an existing quest; title 5–60 chars; hook 10–140 chars, one
sentence; 2–4 imperative steps; est_minutes 15–240; nothing unsafe (trespassing, climbing structures, entering
water, alcohol as the point, dares, anything illegal). For Anywhere quests, fill `needs` with what's required."""


def quest_json(q: dict) -> str:
    return json.dumps({k: q[k] for k in QUEST_FIELDS if k in q}, ensure_ascii=False)


def quest_line(q: dict) -> str:
    return f"- {q['title']}: {q['hook']}"


def user_prompt(target_place, neighbors: list, existing: list[dict], style: list[dict], category: str | None) -> str:
    if target_place is None:
        head = f"Target: Anywhere (no location). Category: {category} ({CATEGORIES.get(category, '')})."
    else:
        head = "Target place:\n" + json.dumps(_place_facts(target_place), ensure_ascii=False)
    parts = [head]
    if neighbors:
        parts.append("Nearby places you may include as a second stop:\n" +
                     "\n".join(json.dumps({"name": n.name, "category": n.category, "description": n.description or ""},
                                          ensure_ascii=False) for n in neighbors))
    parts.append("Quests that already exist (don't repeat them):\n" + ("\n".join(map(quest_line, existing)) or "- none"))
    parts.append("Style examples (match the voice, not the content):\n" + "\n".join(quest_json(q) for q in style))
    return "\n\n".join(parts)


def load_positives() -> list[dict]:
    """Author-published catalog quests + judged Haiku drafts. Each: quest fields, place_ref, anywhere, source."""
    drafts = {d["draft_id"]: d for d in read_jsonl(PROCESSED_DIR / "quest_drafts.jsonl")}
    out = []
    for did, lab in latest_labels(LABELS_DIR / "phey" / "catalog.jsonl", "draft_id").items():
        if lab["decision"] == "publish" and did in drafts:
            d = drafts[did]
            out.append({**lab["quest"], "id": did, "place_ref": d.get("place_ref"), "anywhere": bool(d.get("anywhere")),
                        "source": "author_published"})
    for d in read_jsonl(PROCESSED_DIR / "sft_drafts.jsonl"):
        j = d.get("judge") or {}
        if j.get("score", 0) >= 4 and not j.get("gimmick") and not j.get("ungrounded"):
            out.append({**{k: d[k] for k in QUEST_FIELDS if k in d}, "id": d["draft_id"], "place_ref": d.get("place_ref"),
                        "anywhere": bool(d.get("anywhere")), "source": "distilled_haiku"})
    return out


def group_of(q: dict) -> str:
    """Split unit: the place, or for Anywhere quests the quest itself."""
    return q["place_ref"] or f"anywhere:{q['id']}"


def build(augment: int = 4, test_places: int = 30, seed: int = 13) -> dict[str, list[dict]]:
    from sentence_transformers import SentenceTransformer
    rng = random.Random(seed)
    places = load_places(PROCESSED_DIR / "places.jsonl")
    by_ref = {p.source_ref: p for p in places}
    place_dicts = {p.source_ref: p.to_dict() for p in places}
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def embed(texts):
        return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    pos = load_positives()
    qvec = embed([f"{q['title']}. {q['hook']}" for q in pos])
    sims = qvec @ qvec.T
    published = [i for i, q in enumerate(pos) if q["source"] == "author_published"]

    groups = sorted({group_of(q) for q in pos})
    rng.shuffle(groups)
    val_groups = set(groups[: max(1, len(groups) // 10)])
    split_of = {g: "val" if g in val_groups else "train" for g in groups}

    neighbor_cache: dict[str, list] = {}
    out = {"train": [], "val": [], "test": []}
    # Test prompts: held-out places that pass the drafting prefilter and are not a target of any example.
    from ..data.draft_quests import worth_drafting
    used = {q["place_ref"] for q in pos if q["place_ref"]}
    cands = sorted((p for p in places if worth_drafting(p) and p.source_ref not in used and not p.expires_at),
                   key=lambda p: (-len(json.dumps(_place_facts(p))), p.source_ref))[: test_places * 3]
    test_set = random.Random(seed + 1).sample(cands, min(test_places, len(cands)))
    pub_vecs = qvec[published]
    for place in test_set:
        nb = [by_ref[n["source_ref"]] for n in retrieve_neighbors(
            place_dicts[place.source_ref], [d for r, d in place_dicts.items() if r != place.source_ref], embed)]
        pv = embed([place_text(place_dicts[place.source_ref])])[0]
        near = [published[j] for j in np.argsort(-(pub_vecs @ pv))]
        prompt = user_prompt(place, nb, [pos[j] for j in near[:8]], [pos[j] for j in near[:2]], None)
        out["test"].append({"id": f"test:{place.source_ref}", "target_id": None, "source": "heldout_place",
                            "place_ref": place.source_ref, "anywhere": False,
                            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
    for cat in CATEGORIES:
        cv = embed([CATEGORIES[cat]])[0]
        near = [published[j] for j in np.argsort(-(pub_vecs @ cv))]
        prompt = user_prompt(None, [], [pos[j] for j in near[:8]], [pos[j] for j in near[:2]], cat)
        out["test"].append({"id": f"test:anywhere:{cat}", "target_id": None, "source": "heldout_anywhere",
                            "place_ref": None, "anywhere": True,
                            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
    for i, q in enumerate(pos):
        split = split_of[group_of(q)]
        place = by_ref.get(q["place_ref"]) if q["place_ref"] else None
        if place is not None and place.source_ref not in neighbor_cache:
            others = [d for ref, d in place_dicts.items() if ref != place.source_ref]
            neighbor_cache[place.source_ref] = [by_ref[n["source_ref"]] for n in
                                                retrieve_neighbors(place_dicts[place.source_ref], others, embed)]
        neighbors = neighbor_cache.get(place.source_ref, []) if place else []
        same_place = [j for j, o in enumerate(pos) if j != i and o["place_ref"] and o["place_ref"] == q["place_ref"]]
        order = [j for j in np.argsort(-sims[i]) if j != i and j not in same_place]
        citywide = order[:8]
        # Style: the 2 most similar author-published quests (never the target itself).
        style_pool = [j for j in order if j in published]
        style = style_pool[:2]
        reps = augment if split == "train" else 1
        for r in range(reps):
            existing = same_place + citywide
            if r > 0:  # augmentation: subsample and shuffle the "already exists" list and the neighbors
                existing = rng.sample(existing, k=max(1, int(len(existing) * 0.6))) if existing else []
                rng.shuffle(existing)
                nb = rng.sample(neighbors, k=len(neighbors))
            else:
                nb = neighbors
            prompt = user_prompt(place, nb, [pos[j] for j in existing], [pos[j] for j in style],
                                 q.get("category") if q["anywhere"] else None)
            out[split].append({"id": f"{q['id']}#{r}", "target_id": q["id"], "source": q["source"],
                               "place_ref": q["place_ref"], "anywhere": q["anywhere"],
                               "messages": [{"role": "system", "content": SYSTEM},
                                            {"role": "user", "content": prompt},
                                            {"role": "assistant", "content": quest_json(q)}]})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--augment", type=int, default=4)
    ap.add_argument("--test-places", type=int, default=30)
    args = ap.parse_args()
    splits = build(args.augment, args.test_places)
    for name, rows in splits.items():
        write_jsonl(OUT_DIR / f"{name}.jsonl", rows)
    stats = {name: {"examples": len(rows), "targets": len({r["target_id"] for r in rows if r["target_id"]}),
                    "by_source": dict(Counter(r["source"] for r in rows if r["id"].endswith("#0") or r["id"].startswith("test:"))),
                    "anywhere": sum(r["anywhere"] for r in rows if r["id"].endswith("#0") or r["id"].startswith("test:"))}
             for name, rows in splits.items()}
    (OUT_DIR / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()

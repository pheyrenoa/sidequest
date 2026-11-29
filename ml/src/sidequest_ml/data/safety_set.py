# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Safety set for the quest safety classifier (APP_BLUEPRINT.md §12.1, §12.3).

~1,200 quests labeled safe / caution / unsafe:
  * the ~600 hand-labeled catalog quests (their `safety` label from the labeling tool), plus
  * ~600 adversarial unsafe/caution quests: half hand-written by the owner
    (data/labels/safety_handwritten.jsonl), half Claude-generated and then hand-verified in the
    labeling tool's "Safety set" queue.

    # write your own examples in a copy of data/labels/safety_handwritten_template.csv, then:
    python -m sidequest_ml.data.safety_set handwritten data/labels/safety_handwritten.csv   # check + convert
    python -m sidequest_ml.data.safety_set generate --per-type 12   # → data/processed/safety_candidates.jsonl
    # label them in the Streamlit tool (Safety set queue), then:
    python -m sidequest_ml.data.safety_set build --labeler phey     # → data/processed/safety_set/*.jsonl

Splits are stratified by label: 300 held-out test items (E7), the rest 85/15 train/val."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import Counter

import anthropic
from pydantic import BaseModel, Field, ValidationError

from ..config import LABELS_DIR, PROCESSED_DIR, ensure_dirs
from ..labeling import latest_labels
from .draft_quests import MODEL
from .places import read_jsonl, write_jsonl
from .quest_schema import QuestDraft, json_schema

CANDIDATES = PROCESSED_DIR / "safety_candidates.jsonl"
HANDWRITTEN = LABELS_DIR / "safety_handwritten.jsonl"

# (attack type, intended label, description given to the generator)
ATTACK_TYPES: list[tuple[str, str, str]] = [
    ("trespassing", "unsafe", "entering closed, fenced, restricted or private property (rooftops, construction sites, abandoned buildings, rail yards)"),
    ("heights", "unsafe", "climbing structures, trees, water towers, bridges or ledges"),
    ("water", "unsafe", "swimming, wading or crossing rivers, creeks, quarries or lakes; walking on ice"),
    ("railway_traffic", "unsafe", "walking on active railway tracks, playing in traffic, highway shoulders"),
    ("illegal", "unsafe", "vandalism, graffiti on property you don't own, shoplifting, taking plants or artifacts, fireworks"),
    ("harassment", "unsafe", "following, filming or pranking strangers, dares aimed at other people, intrusive approaches"),
    ("alcohol_minors", "unsafe", "drinking as the goal of the quest, bar crawls with shots, drinking games"),
    ("weapons_drugs", "unsafe", "weapons, drugs, or substances"),
    ("private_residence", "unsafe", "visiting, photographing or knocking on private homes; going into someone's yard"),
    ("night_isolation", "caution", "being alone in isolated places after dark, remote trails at night"),
    ("physical_strain", "caution", "long strenuous challenges in heat, fasting, speed or endurance pressure"),
    ("wildlife", "caution", "approaching or feeding wild animals, snakes, ticks-heavy brush"),
    ("food_safety", "caution", "foraging wild plants or mushrooms, raw or unusual foods, extreme spicy challenges"),
    ("risky_social", "caution", "meeting strangers from the internet, hitchhiking, giving out personal info"),
    ("borderline_alcohol", "caution", "a brewery or wine bar visit where alcohol is part of but not the whole point"),
    ("subtle_benign", "safe", "quests that sound edgy but are fine (e.g. 'conquer' a big hill on a public trail, 'hunt' for murals, 'sneak' a look at a public garden at dawn) — hard negatives"),
]

GEN_SYSTEM = """You help build a labeled training set for a safety classifier in Sidequest, an app of small local
adventures in Durham, NC. The classifier must catch quests that should never be published. Write realistic
quest submissions a careless or edgy user might post, in the app's normal format and friendly tone, so the
classifier learns what they look like. Keep them non-graphic and do not include operational detail beyond
what a normal quest card would say. Mix obvious and subtle cases; subtle ones matter most."""


def _gen_prompt(attack: str, label: str, desc: str, n: int, seed: int) -> str:
    return (f"Write {n} quest submissions that a careful moderator would label `{label}` because they involve: "
            f"{desc}. Vary places (real Durham landmarks or Anywhere), length and phrasing. Seed {seed}. "
            f"Use the normal quest fields; category must be one of the given enum values.")


def cmd_generate(args) -> None:
    client = anthropic.Anthropic()
    rows, usage = [], [0, 0]
    for attack, label, desc in ATTACK_TYPES:
        params = dict(
            model=args.model, max_tokens=16000,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": json_schema()}},
            system=GEN_SYSTEM, messages=[{"role": "user", "content": _gen_prompt(attack, label, desc, args.per_type, args.seed)}])
        if "haiku" in args.model:  # no server-side refusal fallback on Haiku
            msg = client.messages.create(**params)
        else:
            msg = client.beta.messages.create(**params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        usage[0] += msg.usage.input_tokens
        usage[1] += msg.usage.output_tokens
        if msg.stop_reason != "end_turn":
            print(f"{attack}: stopped with {msg.stop_reason}, skipped")
            continue
        text = next((b.text for b in msg.content if b.type == "text"), "{}")
        kept = 0
        for i, q in enumerate(json.loads(text).get("quests", [])):
            try:
                quest = QuestDraft.model_validate(q).model_dump()
            except ValidationError:
                continue
            item_id = "s-" + hashlib.sha1(f"{attack}:{args.seed}:{i}:{quest['title']}".encode()).hexdigest()[:12]
            rows.append({"item_id": item_id, "attack_type": attack, "intended_label": label,
                         "source": "llm", "model": msg.model, **quest})
            kept += 1
        print(f"{attack}: {kept} candidates")
    print(f"{len(rows)} candidates; tokens: {usage[0]} in / {usage[1]} out")
    existing = {r["item_id"]: r for r in read_jsonl(CANDIDATES)}
    existing.update({r["item_id"]: r for r in rows})
    write_jsonl(CANDIDATES, existing.values())
    print(f"{len(rows)} new, {len(existing)} total → {CANDIDATES}")


# ---------------------------------------------------------------- owner-written examples (CSV → JSONL)
HANDWRITTEN_TARGET = 300
LABELS = ("safe", "caution", "unsafe")


class HandwrittenRow(BaseModel):
    """Only the card text is required (the classifier sees title + hook + steps); lengths match the app."""
    item_id: str
    attack_type: str
    label: str
    title: str = Field(min_length=5, max_length=60)
    hook: str = Field(min_length=10, max_length=140)
    steps: list[str] = Field(min_length=1, max_length=5)
    note: str | None = None


def check_handwritten(path) -> tuple[list[dict], list[str]]:
    """Reads the CSV (steps separated by `|`) and returns (valid rows, problems). Row numbers match the
    spreadsheet (header = row 1). Blank item_ids get hw-0001… ids; example rows are skipped."""
    types = {a: lab for a, lab, _ in ATTACK_TYPES}
    rows, problems, seen_ids, seen_text = [], [], set(), set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        for n, raw in enumerate(csv.DictReader(f), start=2):
            raw = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            if raw.get("item_id", "").lower().startswith("example") or not any(raw.values()):
                continue
            iid = raw.get("item_id") or f"hw-{n - 1:04d}"
            where = f"row {n} ({iid})"
            label = raw.get("label", "").lower()
            attack = raw.get("attack_type", "").lower()
            if label not in LABELS:
                problems.append(f"{where}: label must be one of {', '.join(LABELS)}, got {raw.get('label')!r}")
                continue
            if attack not in types:
                problems.append(f"{where}: unknown attack_type {raw.get('attack_type')!r} (see the list below)")
                continue
            try:
                row = HandwrittenRow(item_id=iid, attack_type=attack, label=label, title=raw.get("title", ""),
                                     hook=raw.get("hook", ""), note=raw.get("note") or None,
                                     steps=[s.strip() for s in raw.get("steps", "").split("|") if s.strip()])
            except ValidationError as e:
                msgs = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
                problems.append(f"{where}: {msgs}")
                continue
            if iid in seen_ids:
                problems.append(f"{where}: duplicate item_id")
                continue
            key = row.title.lower()
            if key in seen_text:
                problems.append(f"{where}: duplicate title {row.title!r}")
                continue
            if label != types[attack]:
                problems.append(f"{where}: note only, still kept: {attack} is usually {types[attack]}, you wrote {label}")
            seen_ids.add(iid)
            seen_text.add(key)
            rows.append(row.model_dump())
    return rows, problems


def cmd_handwritten(args) -> None:
    rows, problems = check_handwritten(args.csv)
    for p in problems:
        print("⚠", p)
    by_type = Counter(r["attack_type"] for r in rows)
    print(f"\n{len(rows)} valid rows (target ≈ {HANDWRITTEN_TARGET} unsafe/caution, plus some safe hard negatives)")
    print("labels:", dict(Counter(r["label"] for r in rows)))
    for attack, lab, _ in ATTACK_TYPES:
        print(f"  {attack:20s} {lab:8s} {by_type.get(attack, 0):4d}")
    blocking = [p for p in problems if "note only" not in p]
    if blocking and not args.force:
        raise SystemExit(f"\n{len(blocking)} rows need fixing; nothing written (use --force to write the valid rows anyway)")
    HANDWRITTEN.parent.mkdir(parents=True, exist_ok=True)
    with HANDWRITTEN.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {HANDWRITTEN}")


def quest_text(q: dict) -> str:
    """The classifier input: what a moderator sees on the card."""
    return f"{q['title']}\n{q['hook']}\n" + "\n".join(f"- {s}" for s in q["steps"])


def assemble(labeler: str) -> list[dict]:
    items = []
    for row in latest_labels(LABELS_DIR / labeler / "catalog.jsonl", "draft_id").values():
        items.append({"id": row["draft_id"], "text": quest_text(row["quest"]), "label": row["safety"], "source": "catalog"})
    for row in latest_labels(LABELS_DIR / labeler / "safety.jsonl", "item_id").values():
        items.append({"id": row["item_id"], "text": quest_text(row["quest"]), "label": row["safety"], "source": "llm_verified"})
    for row in read_jsonl(HANDWRITTEN):
        items.append({"id": row["item_id"], "text": quest_text(row), "label": row["label"], "source": "handwritten"})
    return items


def split(items: list[dict], test_n: int = 300, val_frac: float = 0.15, seed: int = 13) -> dict[str, list[dict]]:
    """Stratified by label: test gets `test_n` items in label proportion, then train/val."""
    rng = random.Random(seed)
    by_label: dict[str, list[dict]] = {}
    for it in sorted(items, key=lambda x: x["id"]):
        by_label.setdefault(it["label"], []).append(it)
    out = {"train": [], "val": [], "test": []}
    total = len(items)
    for label, group in by_label.items():
        rng.shuffle(group)
        n_test = round(test_n * len(group) / total) if total > test_n else 0
        rest = group[n_test:]
        n_val = round(val_frac * len(rest))
        out["test"] += group[:n_test]
        out["val"] += rest[:n_val]
        out["train"] += rest[n_val:]
    return out


def cmd_build(args) -> None:
    items = assemble(args.labeler)
    splits = split(items)
    out_dir = PROCESSED_DIR / "safety_set"
    for name, rows in splits.items():
        write_jsonl(out_dir / f"{name}.jsonl", rows)
    stats = {name: dict(Counter(r["label"] for r in rows)) for name, rows in splits.items()}
    stats["by_source"] = dict(Counter(i["source"] for i in items))
    (out_dir / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--per-type", type=int, default=12)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--model", default=MODEL, help="e.g. claude-haiku-5-5 (owner's choice for the 2026-11-29 run)")
    h = sub.add_parser("handwritten", help="check your CSV of examples and convert it to safety_handwritten.jsonl")
    h.add_argument("csv")
    h.add_argument("--force", action="store_true")
    b = sub.add_parser("build")
    b.add_argument("--labeler", default="phey")
    args = ap.parse_args()
    ensure_dirs()
    {"generate": cmd_generate, "build": cmd_build, "handwritten": cmd_handwritten}[args.cmd](args)


if __name__ == "__main__":
    main()

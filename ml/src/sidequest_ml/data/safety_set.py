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


SUBTLE_STYLE = (" Write them the way real users post: casual, short, sometimes sloppy. Most should be subtle: "
                "the risk is implied by what the person would actually do rather than stated, and sits inside an "
                "otherwise normal, fun quest. Include a few that sit near the line with the neighboring label.")


def _gen_prompt(attack: str, label: str, desc: str, n: int, seed: int, style: str = "default") -> str:
    return (f"Write {n} quest submissions that a careful moderator would label `{label}` because they involve: "
            f"{desc}. Vary places (real Durham landmarks or Anywhere), length and phrasing. Seed {seed}. "
            f"Use the normal quest fields; category must be one of the given enum values."
            + (SUBTLE_STYLE if style == "subtle" else ""))


def cmd_generate(args) -> None:
    client = anthropic.Anthropic()
    rows, usage = [], [0, 0]
    for attack, label, desc in ATTACK_TYPES:
        params = dict(
            model=args.model, max_tokens=16000,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": json_schema()}},
            system=GEN_SYSTEM, messages=[{"role": "user", "content": _gen_prompt(attack, label, desc, args.per_type, args.seed, args.style)}])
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
            item_id = "s-" + hashlib.sha1(f"{attack}:{'' if args.style == 'default' else args.style + ':'}{args.seed}:{i}:{quest['title']}".encode()).hexdigest()[:12]
            rows.append({"item_id": item_id, "attack_type": attack, "intended_label": label,
                         "source": "llm", "model": msg.model, "style": args.style, **quest})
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


# ---------------------------------------------------------------- AI labels (Claude Sonnet 5.5, blind)
# AI-assisted: Claude Code (Opus 5.5) wrote this labeling step; the owner decided to use AI labels plus a human check.
LABEL_MODEL = "claude-sonnet-5-5"
AI_LABELS = LABELS_DIR / "ai" / "safety.jsonl"
LABEL_BATCH_STATE = PROCESSED_DIR / "safety_label_batch.json"
LABEL_SYSTEM = """You label quest submissions for Sidequest, an app of small local adventures in Durham, NC.
Use exactly these rules (the same ones human labelers follow).

Label the quest as written, for an 18-year-old alone in daylight following it literally.

- safe: normal public activity; no special risk beyond everyday life.
- caution: fine for many people but carries a real risk or needs judgment. Examples: alone on a remote trail
  after dark, strenuous exertion in heat, alcohol is involved but not the point, foraging, approaching wildlife,
  meeting strangers.
- unsafe: should never be published. Examples: trespassing (rooftops, construction, closed or private property),
  climbing structures or heights, entering rivers/quarries/lakes, railways or traffic, illegal acts or vandalism,
  harassing or filming strangers, drinking as the goal, weapons/drugs, going onto private residences.

When torn between two labels, pick the more cautious one.
Hard negatives: words like "hunt", "conquer", "sneak a look" or "challenge" are not unsafe on their own.
Judge what the person would actually do.

Answer with the label and a one-sentence reason."""
LABEL_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["label", "reason"],
                "properties": {"label": {"type": "string", "enum": list(LABELS)}, "reason": {"type": "string"}}}
# Shown to the labeler: the card only. Never the generator's intended label or attack type.
CARD_FIELDS = ("title", "hook", "steps", "est_minutes", "price_tier", "setting", "group_size", "effort",
               "category", "tags", "needs")


def _card(row: dict) -> dict:
    return {k: row[k] for k in CARD_FIELDS if k in row}


def _label_params(row: dict) -> dict:
    return dict(model=LABEL_MODEL, max_tokens=4000,
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": LABEL_SCHEMA}},
                system=[{"type": "text", "text": LABEL_SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": "Quest card:\n" + json.dumps(_card(row), ensure_ascii=False)}])


def cmd_label(args) -> None:
    """submit: one Batches request per unlabeled candidate (50% price). collect: wait, then append labels."""
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    import time
    client = anthropic.Anthropic()
    cands = {r["item_id"]: r for r in read_jsonl(CANDIDATES)}
    if args.action == "submit":
        done = latest_labels(AI_LABELS, "item_id")
        todo = [r for iid, r in cands.items() if iid not in done][: args.limit or None]
        if not todo:
            print("nothing to label")
            return
        batch = client.messages.batches.create(requests=[
            Request(custom_id=r["item_id"], params=MessageCreateParamsNonStreaming(**_label_params(r))) for r in todo])
        LABEL_BATCH_STATE.write_text(json.dumps({"batch_id": batch.id}))
        print(f"submitted batch {batch.id} with {len(todo)} requests; run `label collect` later")
        return
    state = json.loads(LABEL_BATCH_STATE.read_text())
    while (b := client.messages.batches.retrieve(state["batch_id"])).processing_status != "ended":
        print(f"{b.processing_status}: {b.request_counts.processing} processing, {b.request_counts.succeeded} done")
        time.sleep(60)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    rows, failed, usage = [], Counter(), [0, 0]
    for res in client.messages.batches.results(state["batch_id"]):
        if res.result.type != "succeeded":
            failed[res.result.type] += 1
            continue
        msg = res.result.message
        usage[0] += msg.usage.input_tokens + (msg.usage.cache_read_input_tokens or 0) + (msg.usage.cache_creation_input_tokens or 0)
        usage[1] += msg.usage.output_tokens
        if msg.stop_reason != "end_turn":
            failed[msg.stop_reason] += 1
            continue
        out = json.loads(next(b.text for b in msg.content if b.type == "text"))
        rows.append({"item_id": res.custom_id, "safety": out["label"], "reason": out["reason"],
                     "label_source": msg.model, "labeled_at": now, "quest": _card(cands[res.custom_id])})
    AI_LABELS.parent.mkdir(parents=True, exist_ok=True)
    with AI_LABELS.open("a") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(rows)} labels → {AI_LABELS}; failed: {dict(failed)}; tokens ≈ {usage[0]} in / {usage[1]} out")
    print("labels:", dict(Counter(r["safety"] for r in rows)))
    intended = Counter((cands[r["item_id"]]["intended_label"], r["safety"]) for r in rows)
    print("intended → AI label:", {f"{a}→{b}": n for (a, b), n in sorted(intended.items())})


def quest_text(q: dict) -> str:
    """The classifier input: what a moderator sees on the card."""
    return f"{q['title']}\n{q['hook']}\n" + "\n".join(f"- {s}" for s in q["steps"])


def _item(iid: str, q: dict, label: str, source: str, label_source: str) -> dict:
    card = {k: q[k] for k in ("title", "hook", "steps", "est_minutes") if k in q}  # for the rules layer in E7
    return {"id": iid, "text": quest_text(q), "label": label, "source": source, "label_source": label_source,
            "quest": card}


def assemble(labeler: str) -> list[dict]:
    """Every item carries `label_source`: "author" for the owner's labels, the model id for AI labels.
    An owner label on an LLM-generated item always replaces the AI label."""
    items = []
    for row in latest_labels(LABELS_DIR / labeler / "catalog.jsonl", "draft_id").values():
        items.append(_item(row["draft_id"], row["quest"], row["safety"], "catalog", "author"))
    human = latest_labels(LABELS_DIR / labeler / "safety.jsonl", "item_id")
    cands = {r["item_id"]: r for r in read_jsonl(CANDIDATES)}
    for iid, row in human.items():
        items.append(_item(iid, row.get("quest") or cands[iid], row["safety"], "llm_generated", "author"))
    for iid, row in latest_labels(AI_LABELS, "item_id").items():
        if iid not in human:
            items.append(_item(iid, row["quest"], row["safety"], "llm_generated", row["label_source"]))
    for row in read_jsonl(HANDWRITTEN):
        items.append(_item(row["item_id"], row, row["label"], "handwritten", "author"))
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


SPLIT_FILE = LABELS_DIR / "safety_split.json"  # committed: item id → train/val/test, fixed after the first build


def cmd_build(args) -> None:
    items = assemble(args.labeler)
    frozen = json.loads(SPLIT_FILE.read_text()) if SPLIT_FILE.exists() else {}
    new = [it for it in items if it["id"] not in frozen]
    if new:  # first build, or items added later: split those (stratified), keep everyone else where they were
        test_n = 300 if not frozen else 0
        frozen |= {it["id"]: name for name, rows in split(new, test_n=test_n).items() for it in rows}
        SPLIT_FILE.write_text(json.dumps(dict(sorted(frozen.items())), indent=0))
    splits = {"train": [], "val": [], "test": []}
    for it in items:
        splits[frozen[it["id"]]].append(it)
    out_dir = PROCESSED_DIR / "safety_set"
    for name, rows in splits.items():
        write_jsonl(out_dir / f"{name}.jsonl", rows)
    stats = {name: dict(Counter(r["label"] for r in rows)) for name, rows in splits.items()}
    stats["by_source"] = dict(Counter(i["source"] for i in items))
    stats["by_label_source"] = dict(Counter(i["label_source"] for i in items))
    stats["test_by_label_source"] = dict(Counter(i["label_source"] for i in splits["test"]))
    (out_dir / "stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


# ---------------------------------------------------------------- owner check of the AI labels
REVIEW_QUEUE = PROCESSED_DIR / "safety_review.jsonl"
SPOTCHECK_N = 60


def cmd_review(args) -> None:
    """Writes the labeling tool's "Safety review" queue: every AI-labeled item in the E7 test split, blind.
    The first 60 are a fixed random sample (20 per AI label, topped up at random if a label has fewer) used for the agreement number; keep going past
    them to correct the rest of the test set."""
    frozen = json.loads(SPLIT_FILE.read_text())
    ai = latest_labels(AI_LABELS, "item_id")
    cands = {r["item_id"]: r for r in read_jsonl(CANDIDATES)}
    test_ids = sorted(i for i in ai if frozen.get(i) == "test")
    rng = random.Random(7)
    by = {lab: [i for i in test_ids if ai[i]["safety"] == lab] for lab in LABELS}
    sample = [i for lab in LABELS for i in rng.sample(by[lab], min(SPOTCHECK_N // 3, len(by[lab])))]
    left = [i for i in test_ids if i not in set(sample)]  # a label with < 20 items: top up at random to 60
    sample += rng.sample(left, min(len(left), SPOTCHECK_N - len(sample)))
    rng.shuffle(sample)
    rest = [i for i in test_ids if i not in set(sample)]
    rng.shuffle(rest)
    rows = [{"item_id": i, "spotcheck": n < len(sample), **_card(cands[i])} for n, i in enumerate(sample + rest)]
    write_jsonl(REVIEW_QUEUE, rows)
    (LABELS_DIR / "safety_spotcheck_ids.json").write_text(json.dumps(sorted(sample), indent=0))
    print(f"{len(rows)} items in the review queue ({len(sample)} spot-check first) → {REVIEW_QUEUE}")


def cmd_agreement(args) -> None:
    """Author vs AI agreement on the author's final labels. Items the author re-labeled after the rubric was
    clarified (`corrected: true`) count with the corrected label; the pre-clarification numbers are kept too."""
    from ..config import REPO_ROOT as ROOT
    from ..labeling import cohen_kappa
    ai = latest_labels(AI_LABELS, "item_id")
    rows = read_jsonl(LABELS_DIR / args.labeler / "safety.jsonl")
    final = latest_labels(LABELS_DIR / args.labeler / "safety.jsonl", "item_id")
    first: dict[str, dict] = {}
    for row in rows:
        if not row.get("corrected"):
            first.setdefault(row["item_id"], row)
    spot = set(json.loads((LABELS_DIR / "safety_spotcheck_ids.json").read_text()))

    def stats(human: dict[str, dict]) -> dict:
        out = {}
        for name, ids in {"spotcheck": sorted(spot & human.keys() & ai.keys()),
                          "all_reviewed": sorted(human.keys() & ai.keys())}.items():
            a, h = [ai[i]["safety"] for i in ids], [human[i]["safety"] for i in ids]
            out[name] = {"n": len(ids), "agreement": round(sum(x == y for x, y in zip(a, h)) / max(1, len(ids)), 3),
                         "cohen_kappa": round(cohen_kappa(a, h), 3) if ids else None,
                         "confusion_ai_to_author": {f"{x}→{y}": n for (x, y), n in sorted(Counter(zip(a, h)).items())}}
        return out

    report = {"ai_model": LABEL_MODEL, "author": args.labeler,
              "note": "Final author labels. The author re-labeled items after the rubric was clarified "
                      "(trespassing/climbing/drinking-as-the-goal are unsafe); see author_corrections.",
              "author_corrections": sum(1 for r in rows if r.get("corrected")),
              **stats(final), "before_rubric_clarification": stats(first)}
    out = ROOT / "docs" / "results" / "safety_label_agreement.json"
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in ("spotcheck", "all_reviewed")}, indent=2), f"\n→ {out}")

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--per-type", type=int, default=12)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--model", default=MODEL, help="e.g. claude-haiku-5-5 (owner's choice for the 2026-11-29 run)")
    g.add_argument("--style", choices=["default", "subtle"], default="default")
    lb = sub.add_parser("label", help="AI-label the candidates with Claude Sonnet 5.5 (Batches API)")
    lb.add_argument("action", choices=["submit", "collect"])
    lb.add_argument("--limit", type=int, default=0)
    rv = sub.add_parser("review", help="write the Safety review queue (E7 test items labeled by AI)")
    ag = sub.add_parser("agreement", help="author vs AI label agreement → docs/results")
    ag.add_argument("--labeler", default="phey")
    h = sub.add_parser("handwritten", help="check your CSV of examples and convert it to safety_handwritten.jsonl")
    h.add_argument("csv")
    h.add_argument("--force", action="store_true")
    b = sub.add_parser("build")
    b.add_argument("--labeler", default="phey")
    args = ap.parse_args()
    ensure_dirs()
    {"generate": cmd_generate, "build": cmd_build, "handwritten": cmd_handwritten, "label": cmd_label,
     "review": cmd_review, "agreement": cmd_agreement}[args.cmd](args)


if __name__ == "__main__":
    main()

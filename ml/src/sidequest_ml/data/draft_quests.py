# AI-assisted: Claude Code + Claude (claude.ai); reviewed/modified by Phey.
"""Draft catalog quest candidates for D1 with Claude, then hand them to human labeling.

Per place, Claude writes 0–2 quests in the QuestDraft schema (structured outputs). It returns an
empty list when a place can't support a quest worth going out for; skipping beats a gimmick.
Anywhere quests (no place) are drafted per category. A separate judge pass scores every draft
so the Streamlit labeling tool can show the strongest ones first. Nothing is published from here.

    # Recommended: Message Batches (50% cheaper, async; results usually within an hour)
    python -m sidequest_ml.data.draft_quests submit --per-category-cap 40 --anywhere 4
    python -m sidequest_ml.data.draft_quests collect            # polls, then writes drafts
    python -m sidequest_ml.data.draft_quests judge              # scores drafts 1–5, flags gimmicks
    # Small runs / debugging: synchronous calls
    python -m sidequest_ml.data.draft_quests sync --limit 5

Writes data/processed/quest_drafts.jsonl (one row per candidate, with its place source_ref).
Needs ANTHROPIC_API_KEY (or an `ant auth login` profile).
Note: QuestDraft's wrapper schema must allow `quests` to be an empty list (no minItems)."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from pathlib import Path
from collections import defaultdict

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request
from pydantic import ValidationError

from ..config import PROCESSED_DIR, ensure_dirs
from ..taxonomy import CATEGORIES
from .places import Place, load_places, read_jsonl, write_jsonl
from .quest_schema import QuestDraft, json_schema

MODEL = "claude-opus-5-5"
JUDGE_MODEL = "claude-sonnet-5-5"
PROMPT_VERSION = "catalog-v2"
DRAFTS = PROCESSED_DIR / "quest_drafts.jsonl"
BATCH_STATE = PROCESSED_DIR / "draft_batch.json"
EXCLUDE_REFS: set[str] = set()  # places skipped by --exclude-drafted

SYSTEM = """You write sidequests for Sidequest, an app that gets people in Durham, NC out of their routine
and into experiences they'd actually tell a friend about.

A sidequest is built around ONE specific, real place or experience that is worth going to on its own:
a sunset spot locals love, a niche shop that runs hands-on workshops, a public rooftop with a view, a
café with an unusual specialty, a farm stand, a hidden garden, a hole-in-the-wall with one legendary dish.

THE CORE TEST
Would someone text a friend "you have to go do this"? The place and the real experience it offers must
carry the quest. If it only works because of a game, challenge or gimmick you added, it fails.

GOOD (style illustrations only; don't reuse them, and don't assume these facts about other places):
- Sunset cones at Maple View · Grab a scoop and a rocking chair on the porch as the sun drops over the farm. · [Get there about 30 minutes before sunset. | Order a scoop of whatever seasonal flavor is on the board. | Take a rocking chair facing west and stay until the sky goes pink.]
- Make your own beaded ring · Spend an afternoon at a tiny bead shop's drop-in workshop and leave wearing something you made. · [Check the shop's workshop schedule and book a seat. | Pick your beads from the wall. Staff will help you plan the pattern. | Finish the piece in the session and wear it out the door.]
- Rooftop golden hour downtown · Ride up to a public rooftop terrace and watch the skyline light up. · [Head up in the hour before sunset. | Grab a seat on the side facing the skyline. | Stay until the city lights come on.]

BAD (never write anything like these):
- Bench-to-bench park loop · Hop between five benches and give each a one-word review. (invented game, generic place)
- One-color treasure hunt at a gallery · Pick a color and track it through every piece. (gimmick layered on top of the place)
- Anything built on scavenger lists, ratings, "crown a winner", counting things, six-word stories,
  sketch timers, journaling prompts, or "notice the textures"-style instructions.

RULES
- Use only what the place info supports. Never invent workshops, menu items, rooftops, views, events,
  prices or hours. If the info doesn't say the shop runs workshops, there is no workshop.
- If the info is too thin to know why someone would go, or the place is ordinary (a chain, a generic
  park, an office, a parking lot), return {"quests": []}. An empty list is a good answer.
- Do the thing the place is actually known for, and include insider details the info supports: best
  time to go, what to order, where to sit, whether to book ahead.
- title 5–60 characters, specific, names the place or the thing. hook 10–140 characters, one sentence
  that sells the experience, not a task. Warm and direct, like a friend's tip, no hype.
- 2–4 concrete imperative steps (max 5), each under 200 characters. The first gets you there or set up,
  the last is the payoff. No filler steps.
- est_minutes 15–240, realistic including getting there on site. price_tier: free = $0,
  budget = under $20 per person, splurge = more.
- Safety: nothing involving trespassing, restricted or private areas, climbing structures, unsafe
  heights (public rooftop terraces, decks and observation spots are fine), entering water, wildlife
  contact, alcohol as the point of the quest, driving challenges, dares, approaching strangers in ways
  that could feel intrusive, or anything illegal. Suitable for an 18-year-old student, alone or with friends.
- category: one of the given category keys. effort: how physically/socially demanding it is.
- needs: for Anywhere quests, the items required (e.g. "Watermelon or any fruit"); otherwise [].
- tags: 2–5 lowercase keywords about the experience."""

ANYWHERE_GUIDE = """Anywhere quests have no location but must pass the same core test: a real experience someone
would be glad they did, not a gimmick. Good: watch the sunrise from the highest spot you can walk to, cook
a full dish from a cuisine you've never made, host a tiny tasting of three local snacks for friends.
Bad: photograph five red things, write a haiku about your desk, rate the snacks in your room."""

JUDGE_SYSTEM = """You review candidate sidequests for a Durham, NC adventure app. Score how much someone would
want to actually go do it, given the place info.
5 = would text a friend about it; a real, specific, memorable experience.
4 = solid and worth doing.
3 = fine but forgettable.
2 = generic, or padded with busywork.
1 = a gimmick or invented game carrying an ordinary place, or claims not backed by the place info.
gimmick = true if the fun comes mainly from an added game or challenge (ratings, color hunts,
scavenger lists, timers, writing prompts) rather than the place itself.
ungrounded = true if it states specifics (workshops, dishes, views, hours) the place info doesn't support."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        "gimmick": {"type": "boolean"},
        "ungrounded": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["score", "gimmick", "ungrounded", "reason"],
    "additionalProperties": False,
}

# OSM-style tags that suggest a place is a chain or not a destination.
_SKIP_TAG_KEYS = {"brand", "brand:wikidata"}
_SKIP_CATEGORY_HINTS = {"parking", "office", "bank", "fuel", "atm", "pharmacy", "supermarket", "fast_food"}


def _place_facts(p: Place) -> dict:
    facts = {"name": p.name, "category_hint": p.category, "address": p.address, "description": p.description,
             "source_tags": {k: v for k, v in p.tags.items() if k != "merged_refs"},
             "ends_at": p.expires_at}
    return {k: v for k, v in facts.items() if v}


def worth_drafting(p: Place) -> bool:
    """Cheap prefilter: skip chains, non-destinations and places we know nothing about.
    Hand-picked (manual) places always pass."""
    if p.source == "manual":
        return True
    tags = p.tags or {}
    if any(k in tags for k in _SKIP_TAG_KEYS):
        return False
    if (p.category or "").lower() in _SKIP_CATEGORY_HINTS or str(tags.get("amenity", "")).lower() in _SKIP_CATEGORY_HINTS:
        return False
    informative = [k for k in tags if k not in {"merged_refs", "name", "addr:street", "addr:city",
                                                "addr:postcode", "addr:housenumber"}]
    return bool(p.description) or len(informative) >= 3


def _place_prompt(p: Place, n: int) -> str:
    return (f"Write up to {n} distinct sidequests at this Durham place, or none if it can't pass the core test. "
            f"Category keys: {', '.join(CATEGORIES)}.\n\n<place>\n{json.dumps(_place_facts(p), ensure_ascii=False)}\n</place>")


def _anywhere_prompt(category: str, n: int, seed: int) -> str:
    return (f"{ANYWHERE_GUIDE}\n\nWrite up to {n} distinct Anywhere sidequests (no location: a dorm room, a kitchen, "
            f"a walk around wherever you are) for the category {category} ({CATEGORIES[category]}). Fill `needs` with "
            f"what someone must have on hand. Variation seed {seed}. Fewer strong quests beat more weak ones. "
            f"Category keys: {', '.join(CATEGORIES)}.")


def build_requests(places: list[Place], per_category_cap: int, anywhere_per_category: int,
                   limit: int | None, seed: int = 7) -> list[tuple[str, str, dict]]:
    """Returns (custom_id, user_prompt, meta). Places pass the prefilter, then are sampled with a cap
    per category (manual picks first) so restaurants don't swamp the catalog; time-bound Duke events
    get a single quest."""
    rng = random.Random(seed)
    by_cat: dict[str, list[Place]] = defaultdict(list)
    skipped = 0
    for p in places:
        if worth_drafting(p) and p.source_ref not in EXCLUDE_REFS:
            by_cat[p.category].append(p)
        else:
            skipped += 1
    print(f"prefilter: kept {sum(map(len, by_cat.values()))} places, skipped {skipped}")
    chosen: list[Place] = []
    for cat, ps in sorted(by_cat.items()):
        ps = sorted(ps, key=lambda p: (p.source != "manual", p.source_ref))
        manual, rest = [p for p in ps if p.source == "manual"], [p for p in ps if p.source != "manual"]
        # Places with richer info first, then shuffle within that order's ties.
        rng.shuffle(rest)
        rest.sort(key=lambda p: -len(json.dumps(_place_facts(p))))
        chosen += (manual + rest)[:per_category_cap]
    reqs = []
    for p in chosen:
        n = 1 if p.source == "duke_events" else 2
        cid = "p-" + hashlib.sha1(p.source_ref.encode()).hexdigest()[:16]
        reqs.append((cid, _place_prompt(p, n), {"source_ref": p.source_ref, "anywhere": False}))
    for cat in CATEGORIES:
        for i in range(anywhere_per_category):
            reqs.append((f"a-{cat}-{i}", _anywhere_prompt(cat, 3, i), {"source_ref": None, "anywhere": True}))
    return reqs[:limit] if limit else reqs


def _params(prompt: str) -> dict:
    return {
        "model": MODEL,
        "max_tokens": 16000,
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": json_schema()}},
        # Stable system prompt first so the shared prefix is cached across requests.
        "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": prompt}],
    }


def parse_message(custom_id: str, meta: dict, message) -> tuple[list[dict], list[dict]]:
    """Validate a response into draft rows. Returns (drafts, rejects)."""
    if message.stop_reason == "refusal":
        return [], [{"custom_id": custom_id, "error": "refusal"}]
    if message.stop_reason == "max_tokens":
        return [], [{"custom_id": custom_id, "error": "max_tokens"}]
    text = next((b.text for b in message.content if b.type == "text"), "")
    try:
        raw = json.loads(text)["quests"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        return [], [{"custom_id": custom_id, "error": f"bad json: {e}"}]
    if not raw:
        return [], [{"custom_id": custom_id, "error": "skipped_by_model"}]  # tracked, not a failure
    drafts, rejects = [], []
    for i, q in enumerate(raw):
        try:
            d = QuestDraft.model_validate(q)
        except ValidationError as e:
            rejects.append({"custom_id": custom_id, "index": i, "error": str(e)[:300], "raw": q})
            continue
        if not meta["anywhere"]:
            d.needs = []  # "What you need" chips only appear on Anywhere quests
        drafts.append({"draft_id": f"{custom_id}-{i}", "place_ref": meta["source_ref"], "anywhere": meta["anywhere"],
                       "model": message.model, "prompt_version": PROMPT_VERSION, **d.model_dump()})
    return drafts, rejects


def _save(drafts: list[dict], rejects: list[dict]) -> None:
    existing = {d["draft_id"]: d for d in read_jsonl(DRAFTS)}
    existing.update({d["draft_id"]: d for d in drafts})
    write_jsonl(DRAFTS, existing.values())
    write_jsonl(PROCESSED_DIR / "quest_drafts_rejects.jsonl", rejects)
    skips = sum(r.get("error") == "skipped_by_model" for r in rejects)
    print(f"{len(drafts)} new drafts ({len(existing)} total) → {DRAFTS}; "
          f"{skips} places skipped by the model, {len(rejects) - skips} other rejects")


def cmd_submit(args, client: anthropic.Anthropic) -> None:
    reqs = build_requests(load_places(PROCESSED_DIR / "places.jsonl"), args.per_category_cap, args.anywhere, args.limit)
    batch = client.messages.batches.create(requests=[
        Request(custom_id=cid, params=MessageCreateParamsNonStreaming(**_params(prompt))) for cid, prompt, _ in reqs])
    BATCH_STATE.write_text(json.dumps({"batch_id": batch.id, "meta": {cid: m for cid, _, m in reqs}}))
    print(f"submitted batch {batch.id} with {len(reqs)} requests; run `collect` later")


def cmd_collect(args, client: anthropic.Anthropic) -> None:
    state = json.loads(BATCH_STATE.read_text())
    while (b := client.messages.batches.retrieve(state["batch_id"])).processing_status != "ended":
        print(f"{b.processing_status}: {b.request_counts.processing} processing, {b.request_counts.succeeded} done")
        time.sleep(60)
    drafts, rejects = [], []
    for res in client.messages.batches.results(state["batch_id"]):
        meta = state["meta"][res.custom_id]
        if res.result.type == "succeeded":
            d, r = parse_message(res.custom_id, meta, res.result.message)
            drafts += d
            rejects += r
        else:
            rejects.append({"custom_id": res.custom_id, "error": res.result.type})
    _save(drafts, rejects)


def cmd_sync(args, client: anthropic.Anthropic) -> None:
    reqs = build_requests(load_places(PROCESSED_DIR / "places.jsonl"), args.per_category_cap, args.anywhere, args.limit)
    drafts, rejects = [], []
    for cid, prompt, meta in reqs:
        try:
            # Server-side fallback reruns a refused request on another model (not available in Batches).
            msg = client.beta.messages.create(**_params(prompt), betas=["server-side-fallback-2026-07-01"],
                                              fallbacks="default")
        except anthropic.RateLimitError:
            time.sleep(30)
            continue
        except anthropic.APIStatusError as e:
            rejects.append({"custom_id": cid, "error": f"{e.status_code}: {e.message}"})
            continue
        d, r = parse_message(cid, meta, msg)
        drafts += d
        rejects += r
        print(f"{cid}: {len(d)} ok, {len(r)} rejected/skipped")
    _save(drafts, rejects)


def cmd_judge(args, client: anthropic.Anthropic) -> None:
    """Score each unjudged draft (1–5, gimmick, ungrounded) with a separate model so the labeling
    tool can sort by quality. Self-scores from the drafting call would be inflated."""
    places = {p.source_ref: p for p in load_places(PROCESSED_DIR / "places.jsonl")}
    drafts = read_jsonl(DRAFTS)
    todo = [d for d in drafts if "judge" not in d][: args.limit or None]

    def judge_one(d: dict) -> None:
        place = places.get(d["place_ref"]) if d["place_ref"] else None
        quest = {k: d[k] for k in ("title", "hook", "steps", "est_minutes", "price_tier") if k in d}
        prompt = (f"<place>\n{json.dumps(_place_facts(place), ensure_ascii=False) if place else 'Anywhere (no place)'}\n</place>\n"
                  f"<quest>\n{json.dumps(quest, ensure_ascii=False)}\n</quest>")
        try:
            msg = client.messages.create(
                model=JUDGE_MODEL, max_tokens=2000,
                output_config={"format": {"type": "json_schema", "schema": JUDGE_SCHEMA}},
                system=[{"type": "text", "text": JUDGE_SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": prompt}])
            d["judge"] = json.loads(next(b.text for b in msg.content if b.type == "text"))
            d["judge_model"] = JUDGE_MODEL
        except (anthropic.APIError, json.JSONDecodeError, StopIteration) as e:
            print(f"{d['draft_id']}: judge failed ({e})")

    from concurrent.futures import ThreadPoolExecutor  # AI-assisted (Claude Code): parallel judging
    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(judge_one, todo))
    write_jsonl(DRAFTS, drafts)
    judged = [d["judge"] for d in drafts if "judge" in d]
    if judged:
        good = sum(j["score"] >= 4 and not j["gimmick"] and not j["ungrounded"] for j in judged)
        print(f"{good}/{len(judged)} judged drafts are score ≥4, non-gimmick, grounded")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["submit", "collect", "sync", "judge"])
    ap.add_argument("--per-category-cap", type=int, default=40, help="max places drafted per category")
    ap.add_argument("--anywhere", type=int, default=4, help="Anywhere requests per category (up to 3 quests each)")
    ap.add_argument("--limit", type=int, default=None, help="cap the number of requests/drafts (debugging)")
    # D4 distillation run (generator SFT data): separate output file, other models, skip already-drafted places
    ap.add_argument("--model", default=None, help="drafting model (default: MODEL)")
    ap.add_argument("--judge-model", default=None, help="judge model (default: JUDGE_MODEL)")
    ap.add_argument("--out", default=None, help="drafts file name in data/processed (default: quest_drafts.jsonl)")
    ap.add_argument("--exclude-drafted", action="store_true", help="skip places that have catalog drafts")
    ap.add_argument("--workers", type=int, default=1, help="parallel judge calls")
    args = ap.parse_args()
    global MODEL, JUDGE_MODEL, DRAFTS, BATCH_STATE, EXCLUDE_REFS
    if args.exclude_drafted:
        EXCLUDE_REFS = {d["place_ref"] for d in read_jsonl(DRAFTS) if d.get("place_ref")}
    MODEL = args.model or MODEL
    JUDGE_MODEL = args.judge_model or JUDGE_MODEL
    if args.out:
        DRAFTS = PROCESSED_DIR / args.out
        BATCH_STATE = PROCESSED_DIR / (Path(args.out).stem + "_batch.json")
    ensure_dirs()
    client = anthropic.Anthropic()
    {"submit": cmd_submit, "collect": cmd_collect, "sync": cmd_sync, "judge": cmd_judge}[args.command](args, client)


if __name__ == "__main__":
    main()
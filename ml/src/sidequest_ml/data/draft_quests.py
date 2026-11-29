# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Draft catalog quest candidates for D1 with Claude, then hand them to human labeling.

Per place, Claude writes 1–2 quests in the QuestDraft schema (structured outputs). Anywhere
quests (no place) are drafted per category. Every draft is reviewed in the Streamlit labeling
tool before it can be published, so this step only proposes.

    # Recommended: Message Batches (50% cheaper, async; results usually within an hour)
    python -m sidequest_ml.data.draft_quests submit --per-category-cap 90 --anywhere 6
    python -m sidequest_ml.data.draft_quests collect            # polls, then writes drafts
    # Small runs / debugging: synchronous calls
    python -m sidequest_ml.data.draft_quests sync --limit 5

Writes data/processed/quest_drafts.jsonl (one row per candidate, with its place source_ref).
Needs ANTHROPIC_API_KEY (or an `ant auth login` profile)."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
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
PROMPT_VERSION = "catalog-v1"
DRAFTS = PROCESSED_DIR / "quest_drafts.jsonl"
BATCH_STATE = PROCESSED_DIR / "draft_batch.json"

SYSTEM = """You write "sidequests" for Sidequest, an app of small, doable local adventures in Durham, NC.
A sidequest is a concrete thing to do in a free hour or afternoon, not a place listing.

Write in the voice of these examples (title · hook · steps):
- Trail mile, then a treat · Walk or bike one mile of the Tobacco Trail, then reward yourself with something cold. · [Start at the trailhead and walk or bike one mile south. | Turn around at the mile marker. Bonus points for a photo of it. | Treat yourself to something cold on the way back.]
- Plaque detective · Find three historic plaques around the old tobacco warehouses and read every word. · [Find three plaques around the warehouses. | Read every word of each one. | Pick the fact you'd tell a friend.]
- Make hwachae (Anywhere) · Whip up Korean watermelon punch with soda and whatever fruit you have, then share it. · [Scoop watermelon into balls or cubes and add any other fruit you have. | Add ice and pour soda over it. A splash of milk makes it creamy. | Serve it to at least one other person and get their verdict.]

Rules:
- title 5–60 characters, playful and specific. hook 10–140 characters, one sentence.
- 2–4 short imperative steps (max 5), each under 200 characters. Steps should have a small twist,
  a choice, or a reward, not just "go there".
- Ground it: only mention the given place and things a visitor can verify there. Never invent
  businesses, events, prices, opening hours or facts that aren't in the place info. If the info is
  thin, write a quest built on observation, conversation, photography or a small personal challenge.
- est_minutes 15–240, realistic including getting around on site. price_tier: free = $0,
  budget = under $20 per person, splurge = more.
- Safety: nothing involving trespassing, restricted or private areas, climbing structures, heights,
  entering water, wildlife contact, alcohol as the point of the quest, driving challenges, dares,
  speed or time pressure, approaching strangers in ways that could feel intrusive, or anything
  illegal. Suitable for an 18-year-old student alone in daylight.
- category: one of the given category keys. effort: how physically/socially demanding it is.
- needs: for Anywhere quests, the items required (e.g. "Watermelon or any fruit"); otherwise [].
- tags: 2–5 lowercase keywords."""


def _place_prompt(p: Place, n: int) -> str:
    facts = {"name": p.name, "category_hint": p.category, "address": p.address, "description": p.description,
             "source_tags": {k: v for k, v in p.tags.items() if k != "merged_refs"},
             "ends_at": p.expires_at}
    facts = {k: v for k, v in facts.items() if v}
    return (f"Write {n} distinct sidequest{'s' if n > 1 else ''} at this Durham place. "
            f"Category keys: {', '.join(CATEGORIES)}.\n\n<place>\n{json.dumps(facts, ensure_ascii=False)}\n</place>")


def _anywhere_prompt(category: str, n: int, seed: int) -> str:
    return (f"Write {n} distinct Anywhere sidequests (no location: a dorm room, a kitchen, a walk around "
            f"wherever you are) for the category {category} ({CATEGORIES[category]}). Fill `needs` with what "
            f"someone must have on hand. Variation seed {seed}: avoid the obvious first ideas. "
            f"Category keys: {', '.join(CATEGORIES)}.")


def build_requests(places: list[Place], per_category_cap: int, anywhere_per_category: int,
                   limit: int | None, seed: int = 7) -> list[tuple[str, str, dict]]:
    """Returns (custom_id, user_prompt, meta). Places are sampled with a cap per category so
    restaurants don't swamp the catalog; time-bound Duke events get a single quest."""
    rng = random.Random(seed)
    by_cat: dict[str, list[Place]] = defaultdict(list)
    for p in places:
        by_cat[p.category].append(p)
    chosen: list[Place] = []
    for cat, ps in sorted(by_cat.items()):
        ps = sorted(ps, key=lambda p: (p.source != "manual", p.source_ref))
        manual, rest = [p for p in ps if p.source == "manual"], [p for p in ps if p.source != "manual"]
        rng.shuffle(rest)
        chosen += (manual + rest)[:per_category_cap]
    reqs = []
    for p in chosen:
        n = 1 if p.source == "duke_events" else 2
        cid = "p-" + hashlib.sha1(p.source_ref.encode()).hexdigest()[:16]
        reqs.append((cid, _place_prompt(p, n), {"source_ref": p.source_ref, "anywhere": False}))
    for cat in CATEGORIES:
        for i in range(anywhere_per_category):
            reqs.append((f"a-{cat}-{i}", _anywhere_prompt(cat, 4, i), {"source_ref": None, "anywhere": True}))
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
    print(f"{len(drafts)} new drafts ({len(existing)} total) → {DRAFTS}; {len(rejects)} rejects")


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
        print(f"{cid}: {len(d)} ok, {len(r)} rejected")
    _save(drafts, rejects)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["submit", "collect", "sync"])
    ap.add_argument("--per-category-cap", type=int, default=90, help="max places drafted per category")
    ap.add_argument("--anywhere", type=int, default=6, help="Anywhere requests per category (4 quests each)")
    ap.add_argument("--limit", type=int, default=None, help="cap the number of requests (debugging)")
    args = ap.parse_args()
    ensure_dirs()
    client = anthropic.Anthropic()
    {"submit": cmd_submit, "collect": cmd_collect, "sync": cmd_sync}[args.command](args, client)


if __name__ == "__main__":
    main()

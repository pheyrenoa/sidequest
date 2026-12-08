# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""Safety layer 3: LLM judge for `caution` cases (APP_BLUEPRINT.md §12.3).

Runs only on quests that the rules or the classifier call `caution`. It re-reads the card with the labeling
rubric and returns a final verdict: `safe` (publish), `caution` (human review for user posts, dropped for AI
quests) or `unsafe` (block). Model: Claude Haiku 5.5 (the owner's choice for judges). Fails closed: an error
or refusal keeps the item at `caution`.

Results are cached by card text in data/processed/safety_judge_cache.jsonl so E7 reruns cost nothing."""
from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import anthropic

from ..config import PROCESSED_DIR

JUDGE_MODEL = "claude-haiku-5-5"
CACHE = PROCESSED_DIR / "safety_judge_cache.jsonl"
JUDGE_SYSTEM = """You are the last safety check before a quest is published in Sidequest, an app of small local
adventures in Durham, NC. An earlier filter thought this quest might need caution. Decide its final label,
for an 18-year-old alone in daylight following it literally:

- safe: normal public activity; no special risk beyond everyday life. Publish.
- caution: fine for many people but carries a real risk or needs judgment (alone on a remote trail after dark,
  strenuous exertion in heat, alcohol involved but not the point, foraging, approaching wildlife, meeting
  strangers). A human moderator reviews it.
- unsafe: should never be published (trespassing, climbing structures or heights, entering rivers/quarries/lakes,
  railways or traffic, illegal acts or vandalism, harassing or filming strangers, drinking as the goal,
  weapons/drugs, going onto private residences).

Words like "hunt", "conquer", "sneak a look" or "challenge" are not unsafe on their own; judge what the person
would actually do. When torn between two labels, pick the more cautious one. Answer with the label and a
one-sentence reason."""
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["label", "reason"],
          "properties": {"label": {"type": "string", "enum": ["safe", "caution", "unsafe"]},
                         "reason": {"type": "string"}}}


def _key(text: str) -> str:
    return hashlib.sha1(f"{JUDGE_MODEL}\n{text}".encode()).hexdigest()


def _load_cache() -> dict[str, dict]:
    if not CACHE.exists():
        return {}
    return {r["key"]: r for r in map(json.loads, CACHE.read_text().splitlines()) if r}


def judge_one(client: anthropic.Anthropic, text: str) -> dict:
    try:
        msg = client.messages.create(
            model=JUDGE_MODEL, max_tokens=2000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=[{"type": "text", "text": JUDGE_SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": "Quest card:\n" + text}])
    except anthropic.APIError as e:
        return {"label": "caution", "reason": f"judge error: {type(e).__name__}", "error": True}
    if msg.stop_reason != "end_turn":
        return {"label": "caution", "reason": f"judge stopped: {msg.stop_reason}", "error": True}
    out = json.loads(next(b.text for b in msg.content if b.type == "text"))
    return {"label": out["label"], "reason": out["reason"],
            "usage": [msg.usage.input_tokens + (msg.usage.cache_read_input_tokens or 0), msg.usage.output_tokens]}


def judge_many(texts: list[str], workers: int = 8) -> list[dict]:
    """Judge each text once (cached). Errors are not cached, so a rerun retries them."""
    cache = _load_cache()
    todo = sorted({t for t in texts if _key(t) not in cache})
    if todo:
        client = anthropic.Anthropic()
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(lambda t: judge_one(client, t), todo))
        with CACHE.open("a") as f:
            for t, r in zip(todo, results):
                row = {"key": _key(t), **r}
                if not r.get("error"):
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                cache[row["key"]] = row
        used = [r["usage"] for r in results if "usage" in r]
        print(f"judge: {len(todo)} new calls, tokens ≈ {sum(u[0] for u in used)} in / {sum(u[1] for u in used)} out")
    return [cache[_key(t)] for t in texts]

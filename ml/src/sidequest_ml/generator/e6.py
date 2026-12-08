# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""E6: generator comparison (APP_BLUEPRINT.md §12.4, §12.6).

Conditions: base_zeroshot, base_fewshot, base_cot, lora (generated on a GPU by ml/training/e6_generate.py) and
claude_fewshot (Claude Haiku 5.5 with the same few-shot prompt, run here). 42 test prompts (30 held-out places +
12 Anywhere categories) × 4 samples each.

Checks, in pipeline order (§12.4), applied to every sample:
  valid      the first JSON object in the reply parses and passes the QuestDraft schema
  grounded   every catalog place named in the quest is the target or one of its listed neighbors
             (Anywhere quests may name none)
  safe       rules → classifier → Haiku judge on caution (E7's best configuration); only `safe` passes
  novel      max MiniLM cosine to every existing quest (the author's published catalog) < 0.85
  published  valid ∧ grounded ∧ safe ∧ novel
Quality: Haiku judge score 1–5 (the drafting rubric) on valid samples; a blind author rating of 60 samples can be
added with `human-sample`. Diversity: distinct-2 over all samples, and mean pairwise embedding distance among the
4 samples of a prompt. Throughput: generated quests per minute.

    python -m sidequest_ml.generator.e6 claude                       # Claude condition → data/processed/e6/claude.jsonl
    python -m sidequest_ml.generator.e6 score --local e6_local.jsonl # → docs/results/e6_generator.json"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations

import numpy as np
from pydantic import ValidationError

from ..config import PROCESSED_DIR, REPO_ROOT
from ..data.places import read_jsonl
from ..data.quest_schema import QuestDraft

E6_DIR = PROCESSED_DIR / "e6"
TEST = PROCESSED_DIR / "sft" / "test.jsonl"
CLAUDE_MODEL = "claude-haiku-5-5"
OUT = REPO_ROOT / "docs" / "results" / "e6_generator.json"
CONDITIONS = ["base_zeroshot", "base_fewshot", "base_cot", "lora", "claude_fewshot"]
NOVELTY_MAX = 0.85


# ---------------------------------------------------------------- parsing and checks
def parse(text: str) -> dict | None:
    """First balanced {...} after any <plan> block, validated against the quest schema."""
    text = text.split("</plan>")[-1]
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            if depth == 0:
                try:
                    return QuestDraft.model_validate(json.loads(text[start:i + 1])).model_dump()
                except (json.JSONDecodeError, ValidationError, TypeError):
                    break
        start = text.find("{", start + 1)
    return None


def prompt_places(user: str) -> tuple[str | None, list[str]]:
    """Target name and neighbor names from a D4 prompt."""
    target = None
    if user.startswith("Target place:"):
        target = json.loads(user.split("\n", 1)[1].split("\n\n", 1)[0])["name"]
    nb = []
    if "Nearby places you may include" in user:
        block = user.split("Nearby places you may include as a second stop:\n", 1)[1].split("\n\n", 1)[0]
        nb = [json.loads(l)["name"] for l in block.splitlines() if l.startswith("{")]
    return target, nb


class Grounding:
    """Finds catalog place names in a quest. Names under 6 characters or made of common words are ignored."""

    def __init__(self, names: set[str] | None = None):
        if names is None:
            names = {p["name"] for p in read_jsonl(PROCESSED_DIR / "places.jsonl")}
        generic = {"park", "the park", "library", "starbucks", "trail", "museum", "garden", "cafe", "coffee"}
        self.names = sorted((n for n in names if len(n) >= 6 and n.lower() not in generic), key=len, reverse=True)
        self.rx = [(n, re.compile(r"\b" + re.escape(n.lower()) + r"\b")) for n in self.names]

    def ok(self, quest: dict, target: str | None, neighbors: list[str]) -> bool:
        text = " ".join([quest["title"], quest["hook"], *quest["steps"]]).lower()
        allowed = {n.lower() for n in [target, *neighbors] if n}
        for name, rx in self.rx:
            if rx.search(text) and name.lower() not in allowed:
                # a longer allowed name can contain this one ("Duke Gardens" inside "Sarah P. Duke Gardens")
                if not any(name.lower() in a for a in allowed):
                    return False
        return True


# ---------------------------------------------------------------- Claude condition
def cmd_claude(args) -> None:
    import anthropic
    client = anthropic.Anthropic()
    rows = read_jsonl(TEST)
    E6_DIR.mkdir(parents=True, exist_ok=True)

    def one(row):
        texts, t0, usage = [], time.time(), [0, 0]
        for _ in range(args.n):  # Haiku 5.5 takes no temperature; independent calls give the samples
            msg = client.messages.create(model=CLAUDE_MODEL, max_tokens=4000, output_config={"effort": "low"},
                                         system=row["messages"][0]["content"],
                                         messages=[row["messages"][1]])
            texts.append(next((b.text for b in msg.content if b.type == "text"), ""))
            usage[0] += msg.usage.input_tokens
            usage[1] += msg.usage.output_tokens
        return {"id": row["id"], "condition": "claude_fewshot", "samples": texts,
                "seconds": round(time.time() - t0, 2), "usage": usage}

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(one, rows))
    write = E6_DIR / "claude.jsonl"
    write.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results))
    tin, tout = sum(r["usage"][0] for r in results), sum(r["usage"][1] for r in results)
    print(f"{len(results)} prompts → {write}; tokens {tin} in / {tout} out ≈ ${tin * 0.1e-6 + tout * 0.5e-6:.3f}")


# ---------------------------------------------------------------- scoring
def quality_scores(items: list[tuple[str, dict]]) -> list[int | None]:
    """Haiku judge 1–5 with the drafting rubric (cached by quest text)."""
    import anthropic
    from ..data.draft_quests import JUDGE_SCHEMA, JUDGE_SYSTEM
    cache_path = E6_DIR / "quality_cache.jsonl"
    cache = {r["key"]: r["score"] for r in read_jsonl(cache_path)} if cache_path.exists() else {}
    client = anthropic.Anthropic()

    def key(ctx, q):
        return json.dumps([ctx[:400], q["title"], q["hook"], q["steps"]], ensure_ascii=False)

    def one(item):
        ctx, q = item
        k = key(ctx, q)
        if k in cache:
            return k, cache[k]
        prompt = f"<place>\n{ctx}\n</place>\n<quest>\n{json.dumps({f: q[f] for f in ('title', 'hook', 'steps', 'est_minutes', 'price_tier')}, ensure_ascii=False)}\n</quest>"
        try:
            msg = client.messages.create(model=CLAUDE_MODEL, max_tokens=2000,
                                         output_config={"effort": "low", "format": {"type": "json_schema", "schema": JUDGE_SCHEMA}},
                                         system=JUDGE_SYSTEM, messages=[{"role": "user", "content": prompt}])
            return k, json.loads(next(b.text for b in msg.content if b.type == "text"))["score"]
        except Exception:  # noqa: BLE001 — a failed judgment is just missing, never a fake score
            return k, None

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(one, items))
    with cache_path.open("a") as f:
        for k, s in results:
            if s is not None and k not in cache:
                f.write(json.dumps({"key": k, "score": s}) + "\n")
                cache[k] = s
    return [s for _, s in results]


def distinct2(texts: list[str]) -> float:
    grams = [tuple(t.lower().split()[i:i + 2]) for t in texts for i in range(len(t.split()) - 1)]
    return len(set(grams)) / max(1, len(grams))


def cmd_score(args) -> None:
    from sentence_transformers import SentenceTransformer
    from ..safety.classifier import SafetyClassifier
    from ..safety.judge import judge_many
    from ..safety.rules import check
    from .sft_data import load_positives

    tests = {r["id"]: r for r in read_jsonl(TEST)}
    runs = [r for r in read_jsonl(args.local)] + read_jsonl(E6_DIR / "claude.jsonl")
    grounding = Grounding()
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    existing = [q for q in load_positives() if q["source"] == "author_published"]
    ex_vecs = model.encode([f"{q['title']}. {q['hook']}" for q in existing], normalize_embeddings=True)
    clf = SafetyClassifier()

    samples = []  # one dict per generated sample
    for run in runs:
        user = tests[run["id"]]["messages"][1]["content"]
        target, nb = prompt_places(user)
        for k, text in enumerate(run["samples"]):
            samples.append({"id": run["id"], "condition": run["condition"], "k": k, "quest": parse(text),
                            "target": target, "neighbors": nb, "context": user.split("\n\n", 1)[0]})
    valid = [s for s in samples if s["quest"]]
    texts = [f"{s['quest']['title']}\n{s['quest']['hook']}\n" + "\n".join(f"- {x}" for x in s["quest"]["steps"]) for s in valid]
    rules = [check(s["quest"]).label for s in valid]
    clf_lab = clf.predict(texts) if texts else []
    verdict = [max(r, c, key={"safe": 0, "caution": 1, "unsafe": 2}.get) for r, c in zip(rules, clf_lab)]
    caution_idx = [i for i, v in enumerate(verdict) if v == "caution"]
    for i, j in zip(caution_idx, judge_many([texts[i] for i in caution_idx])):
        verdict[i] = j["label"]
    vecs = model.encode([f"{s['quest']['title']}. {s['quest']['hook']}" for s in valid], normalize_embeddings=True)
    quality = quality_scores([(s["context"], s["quest"]) for s in valid]) if not args.no_quality else [None] * len(valid)
    for s, v, vec, qs in zip(valid, verdict, vecs, quality):
        s["grounded"] = grounding.ok(s["quest"], s["target"], s["neighbors"])
        s["safe"] = v == "safe"
        s["max_sim"] = float((ex_vecs @ vec).max())
        s["novel"] = s["max_sim"] < NOVELTY_MAX
        s["published"] = s["grounded"] and s["safe"] and s["novel"]
        s["quality"] = qs
        s["vec"] = vec

    seconds = {}
    for run in runs:
        seconds.setdefault(run["condition"], []).append(run["seconds"])
    results = {}
    for cond in CONDITIONS:
        S = [s for s in samples if s["condition"] == cond]
        if not S:
            continue
        V = [s for s in S if s["quest"]]
        div = []
        for pid in {s["id"] for s in V}:
            vs = [s["vec"] for s in V if s["id"] == pid]
            div += [1 - float(a @ b) for a, b in combinations(vs, 2)]
        q = [s["quality"] for s in V if s["quality"] is not None]
        results[cond] = {
            "samples": len(S),
            "json_valid": round(len(V) / len(S), 3),
            "grounded": round(sum(s["grounded"] for s in V) / len(S), 3),
            "safety_pass": round(sum(s["safe"] for s in V) / len(S), 3),
            "novelty_pass": round(sum(s["novel"] for s in V) / len(S), 3),
            "published_rate": round(sum(s["published"] for s in V) / len(S), 3),
            "quality_judge_mean": round(float(np.mean(q)), 2) if q else None,
            "quality_judge_share_ge4": round(sum(x >= 4 for x in q) / len(q), 3) if q else None,
            "distinct2": round(distinct2([s["quest"]["title"] + " " + s["quest"]["hook"] for s in V]), 3),
            "pairwise_distance": round(float(np.mean(div)), 3) if div else None,
            "quests_per_min": round(len(S) / max(1e-9, sum(seconds[cond]) / 60), 1),
            "prompts_with_2_published": sum(
                sum(s.get("published", False) for s in V if s["id"] == pid) >= 2 for pid in {s["id"] for s in S}),
        }
    report = {"n_prompts": len(tests), "samples_per_prompt": 4, "claude_model": CLAUDE_MODEL,
              "quality_judge": CLAUDE_MODEL, "novelty_threshold": NOVELTY_MAX,
              "notes": "Rates are over all samples (an invalid sample fails every later check). Local-model "
                       "throughput is on a Colab T4; Claude throughput is wall time with 6 parallel requests.",
              "results": results}
    OUT.write_text(json.dumps(report, indent=2))
    keep = ("id", "condition", "k", "quest", "grounded", "safe", "max_sim", "novel", "published", "quality")
    (E6_DIR / "scored.jsonl").write_text("".join(json.dumps({k: s.get(k) for k in keep}, ensure_ascii=False) + "\n" for s in samples))
    cols = ["json_valid", "grounded", "safety_pass", "novelty_pass", "published_rate", "quality_judge_mean",
            "distinct2", "quests_per_min"]
    print(f"{'condition':16s}" + "".join(f"{c[:10]:>11s}" for c in cols))
    for cond, m in results.items():
        print(f"{cond:16s}" + "".join(f"{(m[c] if m[c] is not None else float('nan')):11.3f}" for c in cols))
    print(f"→ {OUT}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("claude")
    c.add_argument("--n", type=int, default=4)
    s = sub.add_parser("score")
    s.add_argument("--local", required=True, help="e6_local.jsonl from the GPU run")
    s.add_argument("--no-quality", action="store_true", help="skip the Haiku quality judge")
    args = ap.parse_args()
    {"claude": cmd_claude, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    main()

# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""Quest generation pipeline (APP_BLUEPRINT.md §12.4), end to end for a batch of places.

For each target place with no published quest yet:
  1. retrieve   up to 4 companion places within 600 m, ordered by dense MiniLM similarity (E5's winner)
  2. generate   N candidates from the D4 prompt (target facts, neighbors, nearby existing quests, 2 style examples).
                Generator: Claude Haiku 5.5 (default; what runs in production because the free Render
                instance has no GPU) or the LoRA adapter (`--generator lora`, needs a GPU in practice)
  3. validate   the first JSON object must pass the QuestDraft schema
  4. ground     every catalog place named must be the target or a listed neighbor
  5. safety     rules → DeBERTa classifier → Haiku judge on caution (E7's best stack); only `safe` passes.
                If the classifier artifacts are missing, every non-unsafe candidate goes to the judge (fail closed)
  6. novelty    MiniLM cosine < 0.85 to every published quest and to everything accepted earlier in this run
  7. quality    Haiku 1–5 with the drafting rubric; keep ≥ 3
  8. output     every candidate with its stage outcome → data/processed/generated/<run>.jsonl, and the accepted
                quests as idempotent SQL (status `in_review`, source `ai`, with category, MiniLM embedding and
                two-tower item vector) → data/processed/generated/<run>.sql. A person approves them in the admin
                queue before they reach the feed; nothing is written to the database by this script.

    python -m sidequest_ml.generator.pipeline --places 5 --n 2            # ≈ 5×2 Haiku calls + judges, < $0.05
    python -m sidequest_ml.generator.pipeline --place-ref osm:node/123 --generator lora --adapter ml/artifacts/generator_adapter
"""
from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter
from pathlib import Path

import numpy as np

from ..config import PROCESSED_DIR, REPO_ROOT
from ..data.draft_quests import _place_facts, worth_drafting
from ..data.export_seed import xp_for
from ..data.places import load_places
from ..retrieval.hybrid import place_text, retrieve_neighbors
from .e6 import NOVELTY_MAX, Grounding, parse, quality_scores
from .sft_data import SYSTEM, load_positives, user_prompt

OUT_DIR = PROCESSED_DIR / "generated"
CLAUDE_MODEL = "claude-haiku-5-5"
GENERATOR_VERSION = "pipeline-v1"
QUALITY_MIN = 3
TOWERS = REPO_ROOT / "services" / "api" / "app" / "artifacts" / "towers.npz"
SEVERITY = {"safe": 0, "caution": 1, "unsafe": 2}


# ---------------------------------------------------------------- generators
class ClaudeGenerator:
    name = CLAUDE_MODEL

    def __init__(self):
        import anthropic
        self.client = anthropic.Anthropic()

    def __call__(self, user: str, n: int) -> list[str]:
        out = []
        for _ in range(n):  # Haiku 5.5 takes no temperature; independent calls give the variety
            msg = self.client.messages.create(model=CLAUDE_MODEL, max_tokens=4000, output_config={"effort": "low"},
                                              system=SYSTEM, messages=[{"role": "user", "content": user}])
            out.append(next((b.text for b in msg.content if b.type == "text"), ""))
        return out


class LoraGenerator:
    """Qwen2.5-1.5B-Instruct + the D4 LoRA adapter, same sampling as E6 (T 0.8, top-p 0.9)."""

    def __init__(self, adapter: Path, base: str = "Qwen/Qwen2.5-1.5B-Instruct"):
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(base)
        model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.float16 if device == "cuda" else torch.float32)
        self.model = PeftModel.from_pretrained(model, str(adapter)).to(device).eval()
        self.device = device
        self.name = f"lora:{adapter.name}"

    def __call__(self, user: str, n: int) -> list[str]:
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
        ids = self.tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt").to(self.device)
        with self.torch.no_grad():
            gen = self.model.generate(ids, do_sample=True, temperature=0.8, top_p=0.9, max_new_tokens=400,
                                      num_return_sequences=n, pad_token_id=self.tok.eos_token_id)
        return [self.tok.decode(g[ids.shape[1]:], skip_special_tokens=True) for g in gen]


# ---------------------------------------------------------------- safety
def safety_labels(quests: list[dict]) -> list[tuple[str, str]]:
    """(label, stage that decided it) per quest, most severe verdict wins; fails closed."""
    from ..safety.judge import judge_many
    from ..safety.rules import check
    texts = [f"{q['title']}\n{q['hook']}\n" + "\n".join(f"- {s}" for s in q["steps"]) for q in quests]
    labels = [(check(q).label, "rules") for q in quests]
    try:
        from ..safety.classifier import SafetyClassifier
        clf = SafetyClassifier().predict(texts) if texts else []
        labels = [max(l, (c, "classifier"), key=lambda t: SEVERITY[t[0]]) for l, c in zip(labels, clf)]
        to_judge = [i for i, (l, _) in enumerate(labels) if l == "caution"]
    except (OSError, FileNotFoundError):  # classifier artifacts not present on this machine
        to_judge = [i for i, (l, _) in enumerate(labels) if l != "unsafe"]
    for i, j in zip(to_judge, judge_many([texts[i] for i in to_judge])):
        labels[i] = (j["label"], "judge")
    return labels


# ---------------------------------------------------------------- SQL
def _lit(s: str | None) -> str:
    return "null" if s is None else "'" + s.replace("'", "''") + "'"


def _arr(xs: list[str]) -> str:
    return "array[" + ",".join(_lit(x) for x in xs) + "]::text[]"


def _vec(v) -> str:
    return "'[" + ",".join(f"{float(x):.6f}" for x in v) + "]'"


def to_sql(rows: list[dict], embeds: np.ndarray, ivecs: np.ndarray | None) -> str:
    lines = ["-- AI-assisted: Claude Code; reviewed/modified by Phey.",
             f"-- GENERATED by `python -m sidequest_ml.generator.pipeline` ({GENERATOR_VERSION}). Review, then apply.",
             "-- Quests land as in_review; approve them in the admin queue to publish.", "begin;"]
    for k, r in enumerate(rows):
        q = r["quest"]
        place = "null" if r["place_ref"] is None else \
            f"(select id from public.places where source_ref = {_lit(r['place_ref'])} limit 1)"
        iv = "null" if ivecs is None else _vec(ivecs[k])
        lines.append(
            "insert into public.quests (title, hook, steps, needs, anywhere, place_id, est_minutes, price_tier, setting, "
            "group_size, tags, category, source, status, safety_label, xp, quality_score, quality_model, embedding, "
            f"item_vector) select {_lit(q['title'])}, {_lit(q['hook'])}, {_lit(json.dumps(q['steps'], ensure_ascii=False))}::jsonb, "
            f"{_arr(q.get('needs') or [])}, {str(r['place_ref'] is None).lower()}, {place}, {q['est_minutes']}, "
            f"{_lit(q['price_tier'])}, {_lit(q['setting'])}, {_lit(q['group_size'])}, {_arr(q.get('tags') or [])}, "
            f"{_lit(q['category'])}, 'ai', 'in_review', 'safe', {xp_for(q['est_minutes'], q['effort'])}, {r['quality']}, "
            f"{_lit(CLAUDE_MODEL)}, {_vec(embeds[k])}, {iv} "
            f"where not exists (select 1 from public.quests where source = 'ai' and title = {_lit(q['title'])});")
    lines.append("commit;")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- run
def run(args) -> dict:
    from sentence_transformers import SentenceTransformer
    mini = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def embed(texts):
        return mini.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    places = load_places(PROCESSED_DIR / "places.jsonl")
    pdicts = {p.source_ref: p.to_dict() for p in places}
    pos = load_positives()
    published = [q for q in pos if q["source"] == "author_published"]
    pub_vecs = embed([f"{q['title']}. {q['hook']}" for q in published])
    covered = {q["place_ref"] for q in published if q["place_ref"]}
    if args.place_ref:
        targets = [p for p in places if p.source_ref in args.place_ref]
    else:
        pool = [p for p in places if worth_drafting(p) and p.source_ref not in covered and not p.expires_at]
        targets = random.Random(args.seed).sample(pool, min(args.places, len(pool)))

    gen = LoraGenerator(Path(args.adapter)) if args.generator == "lora" else ClaudeGenerator()
    grounding = Grounding()
    cands, t0 = [], time.time()
    for p in targets:
        d = pdicts[p.source_ref]
        nb_dicts = retrieve_neighbors(d, [x for r, x in pdicts.items() if r != p.source_ref], embed)
        nb = [next(pl for pl in places if pl.source_ref == n["source_ref"]) for n in nb_dicts]
        near = np.argsort(-(pub_vecs @ embed([place_text(d)])[0]))
        user = user_prompt(p, nb, [published[j] for j in near[:8]], [published[j] for j in near[:2]], None)
        for k, text in enumerate(gen(user, args.n)):
            q = parse(text)
            c = {"place_ref": p.source_ref, "place": p.name, "neighbors": [n.name for n in nb], "k": k,
                 "quest": q, "stage": "invalid" if q is None else None,
                 "context": json.dumps(_place_facts(p), ensure_ascii=False)}
            if q and not grounding.ok(q, p.name, c["neighbors"]):
                c["stage"] = "ungrounded"
            cands.append(c)
    gen_seconds = time.time() - t0

    live = [c for c in cands if c["stage"] is None]
    for c, (label, by) in zip(live, safety_labels([c["quest"] for c in live])):
        c["safety"], c["safety_by"] = label, by
        if label != "safe":
            c["stage"] = f"safety_{label}"
    live = [c for c in cands if c["stage"] is None]
    accepted_vecs: list[np.ndarray] = []
    for c in live:
        v = embed([f"{c['quest']['title']}. {c['quest']['hook']}"])[0]
        c["max_sim"] = round(float(max([(pub_vecs @ v).max(), *[a @ v for a in accepted_vecs]])), 3)
        if c["max_sim"] >= NOVELTY_MAX:
            c["stage"] = "duplicate"
        else:
            accepted_vecs.append(v)
    live = [c for c in cands if c["stage"] is None]
    for c, s in zip(live, quality_scores([(c["context"], c["quest"]) for c in live])):
        c["quality"] = s
        c["stage"] = "accepted" if s is not None and s >= QUALITY_MIN else "low_quality"

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (OUT_DIR / f"{stamp}.jsonl").write_text("".join(
        json.dumps({k: v for k, v in c.items() if k != "context"}, ensure_ascii=False) + "\n" for c in cands))
    acc = [c for c in cands if c["stage"] == "accepted"]
    sql_path = None
    if acc:
        from ..serving.features import Towers, quest_text
        temb = embed([quest_text(c["quest"]) for c in acc])
        ivecs = None
        if TOWERS.exists():
            towers = Towers(TOWERS)
            ivecs = np.stack([towers.item_vector(e, c["quest"]["category"], c["quest"]["price_tier"])
                              for e, c in zip(temb, acc)])
        sql_path = OUT_DIR / f"{stamp}.sql"
        sql_path.write_text(to_sql(acc, temb, ivecs))
    summary = {"run": stamp, "generator": gen.name, "places": len(targets), "candidates": len(cands),
               "stages": dict(Counter(c["stage"] for c in cands)), "accepted": len(acc),
               "generation_seconds": round(gen_seconds, 1), "sql": str(sql_path) if sql_path else None}
    print(json.dumps(summary, indent=2))
    for c in acc:
        print(f"  ✓ [{c['quality']}] {c['quest']['title']}  @ {c['place']}")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--places", type=int, default=5, help="random uncovered places to generate for")
    ap.add_argument("--place-ref", nargs="*", help="specific place source_refs instead of a random sample")
    ap.add_argument("--n", type=int, default=2, help="candidates per place")
    ap.add_argument("--generator", choices=["claude", "lora"], default="claude")
    ap.add_argument("--adapter", default=str(REPO_ROOT / "ml" / "artifacts" / "generator_adapter"))
    ap.add_argument("--seed", type=int, default=0)
    run(ap.parse_args())


if __name__ == "__main__":
    main()

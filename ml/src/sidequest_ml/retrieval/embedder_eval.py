# AI-assisted: Claude Code; reviewed/modified by Phey.
"""E5: embedder selection + hybrid retrieval eval (APP_BLUEPRINT.md §12.4, §12.6).

Task (the generator's neighbor-place retrieval): query = a target place; candidates = every catalog place within
600 m (up to the 40 nearest); relevant = a good companion stop for a multi-stop quest built around the target.

    python -m sidequest_ml.retrieval.embedder_eval build            # 150 target places → data/processed/retrieval/
    python -m sidequest_ml.retrieval.embedder_eval judge             # LLM relevance grades (0/1/2), cached
    python -m sidequest_ml.retrieval.embedder_eval run               # → docs/results/e5_retrieval.json

Grades come from an LLM judge over the *whole* candidate set of each query (no pooling bias: every candidate is
graded, not just what some system retrieved). Binary metrics (Recall@5, MRR) count grade 2 as relevant; nDCG@5
uses the graded scale. Baselines: random order and nearest-first (pure geography)."""
from __future__ import annotations

import argparse
import json
from collections import Counter

import anthropic
import numpy as np

from ..config import LABELS_DIR, PROCESSED_DIR
from ..data.places import read_jsonl, write_jsonl
from ..recsys.embed import embed_texts
from ..recsys.experiments import _write
from ..taxonomy import CATEGORIES
from .hybrid import BM25, EMBEDDERS, RERANK_TOP, Reranker, neighbors, place_text, rrf

OUT = PROCESSED_DIR / "retrieval"
QUERIES = OUT / "eval_queries.jsonl"
GRADES = LABELS_DIR / "retrieval" / "llm_grades.jsonl"  # committed with the other labels (small, reproducible)
N_QUERIES, MIN_NEIGHBORS, MAX_CANDIDATES, K = 150, 10, 40, 5
JUDGE_MODEL = "claude-haiku-5-5"  # owner: cheapest model for bulk judging
PROMPT_VERSION = "e5-v1"

JUDGE_SYSTEM = """You help evaluate a retrieval system for Sidequest, an app of small local adventures in Durham, NC.
Some quests have more than one stop: a quest is built around a target place, then 1–2 nearby places are added as
companion stops. For each nearby place, rate how good a companion stop it would be for a quest built around the target:
2 = great fit: natural to combine in one outing; it shares the theme or clearly complements it (coffee then the
    bookshop next door; a mural then the gallery around the corner; a trail then the taproom at the trailhead)
1 = could work, but the link is weak or generic
0 = poor fit: unrelated, a utility or errand, a near-duplicate of the target with nothing added, or makes no sense together
Judge from the place names and descriptions only. Return one rating per nearby place, using its id."""

GRADE_SCHEMA = {
    "type": "object",
    "properties": {"ratings": {"type": "array", "items": {
        "type": "object", "properties": {"id": {"type": "string"}, "grade": {"type": "integer", "enum": [0, 1, 2]}},
        "required": ["id", "grade"], "additionalProperties": False}}},
    "required": ["ratings"], "additionalProperties": False,
}


# ---------------------------------------------------------------- build
def load_places() -> list[dict]:
    return [p for p in read_jsonl(PROCESSED_DIR / "places.jsonl") if not p.get("expires_at")]  # events are short-lived


def build(seed: int = 5) -> None:
    """150 targets with ≥ 10 neighbors, stratified by category with a cap so food (40% of places) doesn't dominate."""
    places = load_places()
    rng = np.random.default_rng(seed)
    pool = [(p, neighbors(p, places, cap=MAX_CANDIDATES)) for p in places]
    pool = [(p, nb) for p, nb in pool if len(nb) >= MIN_NEIGHBORS]
    by_cat: dict[str, list] = {}
    for item in pool:
        by_cat.setdefault(item[0]["category"], []).append(item)
    for c in by_cat:
        by_cat[c] = [by_cat[c][i] for i in rng.permutation(len(by_cat[c]))]
    picked, cap = [], 40
    while len(picked) < N_QUERIES and any(by_cat.values()):  # round-robin across categories
        for c in sorted(by_cat):
            if by_cat[c] and sum(p["category"] == c for p, _ in picked) < cap and len(picked) < N_QUERIES:
                picked.append(by_cat[c].pop())
    rows = [{"qid": p["source_ref"], "target": p, "candidates": [n["source_ref"] for n in nb]} for p, nb in picked]
    write_jsonl(QUERIES, rows)
    print(f"{len(rows)} queries, {sum(len(r['candidates']) for r in rows)} candidates; "
          f"by category: {dict(Counter(r['target']['category'] for r in rows))}")


# ---------------------------------------------------------------- LLM grades
def judge(limit: int | None = None) -> None:
    places = {p["source_ref"]: p for p in load_places()}
    done = {g["qid"] for g in read_jsonl(GRADES)}
    todo = [q for q in read_jsonl(QUERIES) if q["qid"] not in done][: limit or None]
    client = anthropic.Anthropic()
    tok_in = tok_out = 0
    GRADES.parent.mkdir(parents=True, exist_ok=True)
    for n, q in enumerate(todo, 1):
        cands = [{"id": f"c{i}", "place": place_text(places[ref])} for i, ref in enumerate(q["candidates"])]
        prompt = (f"<target>\n{place_text(q['target'])}\n</target>\n<nearby>\n"
                  f"{json.dumps(cands, ensure_ascii=False)}\n</nearby>")
        msg = client.messages.create(
            model=JUDGE_MODEL, max_tokens=4000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": GRADE_SCHEMA}},
            system=[{"type": "text", "text": JUDGE_SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}])
        tok_in += msg.usage.input_tokens
        tok_out += msg.usage.output_tokens
        if msg.stop_reason != "end_turn":
            print(f"{q['qid']}: stopped with {msg.stop_reason}, skipped")
            continue
        text = next((b.text for b in msg.content if b.type == "text"), "{}")
        ids = {c["id"]: ref for c, ref in zip(cands, q["candidates"])}
        grades = {ids[r["id"]]: int(r["grade"]) for r in json.loads(text).get("ratings", []) if r["id"] in ids}
        if len(grades) < len(ids):
            print(f"{q['qid']}: only {len(grades)}/{len(ids)} graded, skipped")
            continue
        with GRADES.open("a") as f:
            f.write(json.dumps({"qid": q["qid"], "grades": grades, "model": msg.model,
                                "prompt_version": PROMPT_VERSION}) + "\n")
        if n % 25 == 0:
            print(f"{n}/{len(todo)} queries graded")
    print(f"done; tokens {tok_in} in / {tok_out} out")


# ---------------------------------------------------------------- metrics
def metrics(order: list[str], grades: dict[str, int], k: int = K) -> dict[str, float]:
    rel = [g for g in grades.values() if g == 2]
    top = order[:k]
    hits = sum(grades.get(r, 0) == 2 for r in top)
    dcg = sum((2 ** grades.get(r, 0) - 1) / np.log2(i + 2) for i, r in enumerate(top))
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / np.log2(i + 2) for i, g in enumerate(ideal))
    rr = next((1 / (i + 1) for i, r in enumerate(order) if grades.get(r, 0) == 2), 0.0)
    return {"recall@5": hits / min(len(rel), k) if rel else np.nan, "ndcg@5": dcg / idcg if idcg else np.nan,
            "mrr": rr if rel else np.nan}


def _summary(rows: list[dict]) -> dict:
    return {m: float(np.nanmean([r[m] for r in rows])) for m in ("recall@5", "ndcg@5", "mrr")}


def paired_bootstrap(a: list[dict], b: list[dict], metric: str = "ndcg@5", n: int = 2000, seed: int = 0) -> dict:
    """95% CI of mean(a − b) over queries, resampling queries (paired: same query in both). AI-assisted (Claude Code)."""
    d = np.array([x[metric] - y[metric] for x, y in zip(a, b)])
    d = d[~np.isnan(d)]
    rng = np.random.default_rng(seed)
    boots = d[rng.integers(0, len(d), (n, len(d)))].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"diff": float(d.mean()), "lo": float(lo), "hi": float(hi)}


def run(models: tuple[str, ...] = tuple(EMBEDDERS)) -> dict:
    places = {p["source_ref"]: p for p in load_places()}
    grades = {g["qid"]: g["grades"] for g in read_jsonl(GRADES)}
    queries = [q for q in read_jsonl(QUERIES) if q["qid"] in grades]
    if not queries:
        raise SystemExit("no graded queries; run `judge` first")
    refs = sorted({r for q in queries for r in q["candidates"]} | {q["qid"] for q in queries})
    idx = {r: i for i, r in enumerate(refs)}
    texts = [place_text(places[r]) for r in refs]
    rng = np.random.default_rng(0)
    reranker = Reranker()
    per: dict[str, list[dict]] = {}

    def add(name: str, q: dict, order) -> None:
        per.setdefault(name, []).append(metrics([q["candidates"][i] for i in order], grades[q["qid"]]))

    bm25_scores = {}
    for q in queries:
        n = len(q["candidates"])
        add("random", q, rng.permutation(n))
        add("nearest_first", q, np.arange(n))  # candidates are stored nearest first
        docs = [texts[idx[r]] for r in q["candidates"]]
        s = BM25(docs).scores(place_text(q["target"]))
        bm25_scores[q["qid"]] = s
        add("bm25", q, np.argsort(-s, kind="stable"))
    for m in models:
        e = EMBEDDERS[m]
        D = embed_texts([e.doc_prefix + t for t in texts], OUT, e.name)
        Q = embed_texts([e.query_prefix + place_text(q["target"]) for q in queries], OUT, e.name)
        for qi, q in enumerate(queries):
            dense = D[[idx[r] for r in q["candidates"]]] @ Q[qi]
            add(f"dense_{m}", q, np.argsort(-dense, kind="stable"))
            fused = np.argsort(-rrf(bm25_scores[q["qid"]], dense), kind="stable")
            add(f"hybrid_{m}", q, fused)
            docs = [texts[idx[r]] for r in q["candidates"]]
            add(f"hybrid_rerank_{m}", q, reranker.rerank(place_text(q["target"]), docs, fused, RERANK_TOP))
    results = {name: _summary(rows) for name, rows in per.items()}
    for name, r in results.items():
        print(f"{name:26s} R@5={r['recall@5']:.3f} nDCG@5={r['ndcg@5']:.3f} MRR={r['mrr']:.3f}")
    best = max(results, key=lambda n: results[n]["ndcg@5"])
    vs_best = {n: paired_bootstrap(per[best], per[n]) for n in per if n != best}
    print(f"best by nDCG@5: {best}; 95% CI of (best - other) nDCG@5:")
    for n, ci in vs_best.items():
        print(f"  {n:26s} {ci['diff']:+.3f} [{ci['lo']:+.3f}, {ci['hi']:+.3f}]")
    all_g = [g for q in queries for g in grades[q["qid"]].values()]
    out = {"queries": len(queries), "candidates": len(all_g), "grade_distribution": dict(Counter(all_g)),
           "judge_model": JUDGE_MODEL, "prompt_version": PROMPT_VERSION, "k": K, "rerank_top": RERANK_TOP,
           "results": results, "best": best, "best_minus_other_ndcg5_ci95": vs_best,
           "notes": "Relevance = LLM-graded companion-stop fit (2 = relevant). Human spot-check of the grades: pending."}
    _write("e5_retrieval.json", out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    j = sub.add_parser("judge")
    j.add_argument("--limit", type=int, default=None)
    sub.add_parser("run")
    args = ap.parse_args()
    {"build": lambda: build(), "judge": lambda: judge(args.limit), "run": lambda: run()}[args.cmd]()


if __name__ == "__main__":
    main()

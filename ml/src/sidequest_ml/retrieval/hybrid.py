# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Neighbor-place retrieval for the generator (APP_BLUEPRINT.md §12.4 (a)).

Production path (chosen by E5, docs/ITERATIONS.md #2): geo filter (600 m) → dense MiniLM similarity → top 4.
`retrieve_neighbors` below; in the API/worker the dense step is pgvector over `places.embedding`.

The BM25, reciprocal-rank-fusion and cross-encoder pieces stay here because E5 compares against them: on 150
LLM-graded queries every hybrid and hybrid+rerank variant scored *below* dense MiniLM alone (nDCG@5 0.50–0.52 vs
0.556). Embedding models need their own prefixes (e5: "query: "/"passage: ", bge: a query instruction), handled
in EMBEDDERS."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np

from ..data.places import haversine_m
from ..taxonomy import CATEGORIES

RADIUS_M = 600
TOP_NEIGHBORS = 4
RRF_K = 60
RERANK_TOP = 30
CROSS_ENCODER = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@dataclass(frozen=True)
class Embedder:
    name: str
    query_prefix: str = ""
    doc_prefix: str = ""


EMBEDDERS = {
    "minilm": Embedder("sentence-transformers/all-MiniLM-L6-v2"),
    "bge-small": Embedder("BAAI/bge-small-en-v1.5", query_prefix="Represent this sentence for searching relevant passages: "),
    "e5-small": Embedder("intfloat/e5-small-v2", query_prefix="query: ", doc_prefix="passage: "),
}

_TAG_KEYS = ("amenity", "shop", "leisure", "tourism", "historic", "cuisine", "artwork_type", "craft", "venue")


def place_text(p: dict) -> str:
    """What every retriever sees: name, category, OSM kind tags, description."""
    tags = p.get("tags") or {}
    kinds = [str(tags[k]).replace("_", " ").replace(";", ", ") for k in _TAG_KEYS if tags.get(k)]
    parts = [p["name"], CATEGORIES.get(p["category"], p["category"])] + kinds
    if p.get("description"):
        parts.append(p["description"])
    return ". ".join(parts)


def neighbors(target: dict, places: list[dict], radius_m: float = RADIUS_M, cap: int | None = None) -> list[dict]:
    """Places within radius_m of the target (not the target itself), nearest first."""
    out = []
    for p in places:
        if p["source_ref"] == target["source_ref"]:
            continue
        d = haversine_m(target["lat"], target["lng"], p["lat"], p["lng"])
        if d <= radius_m:
            out.append((d, p))
    out.sort(key=lambda t: t[0])
    return [p for _, p in out[:cap]]



def retrieve_neighbors(target: dict, places: list[dict], embed, top: int = TOP_NEIGHBORS,
                       radius_m: float = RADIUS_M) -> list[dict]:
    """Production neighbor retrieval: places within radius_m, ordered by MiniLM cosine similarity to the target.

    `embed(texts) -> np.ndarray` must return L2-normalized MiniLM vectors (EMBEDDERS["minilm"], no prefixes).
    AI-assisted (Claude Code)."""
    cands = neighbors(target, places, radius_m)
    if not cands:
        return []
    vecs = embed([place_text(target)] + [place_text(p) for p in cands])
    sims = vecs[1:] @ vecs[0]
    return [cands[i] for i in np.argsort(-sims, kind="stable")[:top]]

# ---------------------------------------------------------------- BM25 (Robertson & Zaragoza)
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "and", "of", "at", "in", "on", "for", "to", "with", "by", "is", "it", "s"}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.toks = [tokenize(d) for d in docs]
        self.k1, self.b = k1, b
        self.avgdl = sum(map(len, self.toks)) / max(len(self.toks), 1)
        df = Counter(t for d in self.toks for t in set(d))
        n = len(self.toks)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def scores(self, query: str) -> np.ndarray:
        q = tokenize(query)
        out = np.zeros(len(self.toks))
        for i, d in enumerate(self.toks):
            tf = Counter(d)
            norm = self.k1 * (1 - self.b + self.b * len(d) / max(self.avgdl, 1e-9))
            out[i] = sum(self.idf.get(t, 0.0) * tf[t] * (self.k1 + 1) / (tf[t] + norm) for t in q if t in tf)
        return out


# ---------------------------------------------------------------- fusion + rerank
def ranks(scores: np.ndarray) -> np.ndarray:
    """0-based rank of each item (0 = best)."""
    r = np.empty(len(scores), dtype=int)
    r[np.argsort(-scores, kind="stable")] = np.arange(len(scores))
    return r


def rrf(*score_lists: np.ndarray, k: int = RRF_K) -> np.ndarray:
    """Reciprocal rank fusion (Cormack et al., SIGIR 2009): Σ 1 / (k + rank), rank 1-based."""
    return sum(1.0 / (k + ranks(s) + 1) for s in score_lists)


class Reranker:
    def __init__(self, model: str = CROSS_ENCODER):
        from sentence_transformers import CrossEncoder
        from ..recsys.embed import _device
        self.model = CrossEncoder(model, device=_device())

    def rerank(self, query: str, docs: list[str], order: np.ndarray, top: int = RERANK_TOP) -> np.ndarray:
        """Re-sorts the first `top` items of `order` by cross-encoder score; the rest keep their order."""
        head = list(order[:top])
        s = self.model.predict([(query, docs[i]) for i in head], show_progress_bar=False)
        head = [head[i] for i in np.argsort(-np.asarray(s), kind="stable")]
        return np.array(head + list(order[top:]), dtype=int)

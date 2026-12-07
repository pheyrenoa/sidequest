# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Label bookkeeping: latest-label-wins reads, the fixed agreement sample, Cohen's kappa."""
from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from .data.places import read_jsonl

AGREEMENT_N = 100


def latest_labels(path: Path, key: str) -> dict[str, dict]:
    """Labels are append-only; the last row for an item is the current label."""
    out: dict[str, dict] = {}
    for row in read_jsonl(path):
        out[row[key]] = row
    return out


def agreement_sample(ids: list[str], n: int = AGREEMENT_N, salt: str = "sidequest-kappa") -> set[str]:
    """Deterministic sample (stable as new drafts are added) for double labeling."""
    ranked = sorted(ids, key=lambda i: hashlib.sha256(f"{salt}:{i}".encode()).hexdigest())
    return set(ranked[:n])


def cohen_kappa(a: list[str], b: list[str]) -> float:
    if len(a) != len(b) or not a:
        raise ValueError("need two equal-length, non-empty label lists")
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def agreement_report(path_a: Path, path_b: Path, key: str, fields: list[str]) -> dict:
    """κ per field over items both annotators labeled. Catalog fields live under row['quest']."""
    la, lb = latest_labels(path_a, key), latest_labels(path_b, key)
    both = sorted(set(la) & set(lb))
    report = {"n": len(both)}

    def get(row: dict, f: str):
        return row.get(f, (row.get("quest") or {}).get(f))

    for f in fields:
        xs = [str(get(la[i], f)) for i in both]
        ys = [str(get(lb[i], f)) for i in both]
        report[f] = round(cohen_kappa(xs, ys), 3) if both else None
    return report


if __name__ == "__main__":
    import argparse
    import json

    from .config import LABELS_DIR

    ap = argparse.ArgumentParser(description="Cohen's kappa between two annotators")
    ap.add_argument("labeler_a")
    ap.add_argument("labeler_b")
    ap.add_argument("--queue", default="catalog", choices=["catalog", "safety"])
    args = ap.parse_args()
    key = "draft_id" if args.queue == "catalog" else "item_id"
    fields = ["safety", "category", "price_tier", "effort", "setting", "group_size", "decision"] \
        if args.queue == "catalog" else ["safety"]
    print(json.dumps(agreement_report(LABELS_DIR / args.labeler_a / f"{args.queue}.jsonl",
                                      LABELS_DIR / args.labeler_b / f"{args.queue}.jsonl", key, fields), indent=2))

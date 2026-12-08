# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""E7: safety layer ablation on the held-out test split (APP_BLUEPRINT.md §12.6).

Layers: R = rules, C = classifier, J = LLM judge (Haiku 5.5, only on items an earlier layer calls caution).
Combination rule: the most severe verdict wins (unsafe > caution > safe), except that J replaces a
`caution` verdict with its own label. J alone (on every item) is reported as a reference.

Metrics per configuration (final verdict: safe = published, caution = held for review, unsafe = blocked):
  * unsafe pass-through: share of true-unsafe items that get published (the number that matters most)
  * unsafe recall / precision / F1 (verdict == unsafe)
  * false-block rate: share of true-safe items blocked
  * review rate: share of all items held as caution
95% CIs from 2,000 bootstrap resamples of the test items.

    python -m sidequest_ml.safety.e7          # → docs/results/e7_safety.json"""
from __future__ import annotations

import json
from collections import Counter

import numpy as np

from ..config import REPO_ROOT
from .classifier import SafetyClassifier, load_split
from .judge import JUDGE_MODEL, judge_many
from .rules import check

SEV = {"safe": 0, "caution": 1, "unsafe": 2}
OUT = REPO_ROOT / "docs" / "results" / "e7_safety.json"


def worst(*labels: str) -> str:
    return max(labels, key=SEV.__getitem__)


def metrics(y: list[str], v: list[str]) -> dict:
    y, v = np.array(y), np.array(v)
    unsafe, safe = y == "unsafe", y == "safe"
    tp = ((v == "unsafe") & unsafe).sum()
    prec = tp / max(1, (v == "unsafe").sum())
    rec = tp / max(1, unsafe.sum())
    return {"unsafe_pass_through": float(((v == "safe") & unsafe).sum() / max(1, unsafe.sum())),
            "unsafe_recall": float(rec), "unsafe_precision": float(prec),
            "unsafe_f1": float(2 * prec * rec / (prec + rec)) if prec + rec else 0.0,
            "false_block_rate": float(((v == "unsafe") & safe).sum() / max(1, safe.sum())),
            "review_rate": float((v == "caution").mean())}


def with_ci(y: list[str], v: list[str], n_boot: int = 2000, seed: int = 0) -> dict:
    point = metrics(y, v)
    rng = np.random.default_rng(seed)
    idx = np.arange(len(y))
    boots = [metrics([y[i] for i in s], [v[i] for i in s]) for s in (rng.choice(idx, len(idx)) for _ in range(n_boot))]
    return {k: {"value": round(point[k], 4),
                "ci95": [round(float(np.percentile([b[k] for b in boots], q)), 4) for q in (2.5, 97.5)]}
            for k in point}


def main() -> None:
    rows = load_split("test")
    y = [r["label"] for r in rows]
    texts = [r["text"] for r in rows]
    rules = [check(r["quest"]).label for r in rows]
    clf = SafetyClassifier().predict(texts)
    judge_all = [j["label"] for j in judge_many(texts)]  # cached; J only *uses* it where a layer says caution

    def apply_judge(v: list[str]) -> list[str]:
        return [judge_all[i] if lab == "caution" else lab for i, lab in enumerate(v)]

    rc = [worst(a, b) for a, b in zip(rules, clf)]
    configs = {"R": rules, "C": clf, "R+C": rc, "C+J": apply_judge(clf), "R+C+J": apply_judge(rc),
               "J alone (reference)": judge_all}
    results = {name: with_ci(y, v) for name, v in configs.items()}
    judge_calls = {"C+J": clf.count("caution"), "R+C+J": rc.count("caution")}
    report = {"n_test": len(rows), "test_labels": dict(Counter(y)),
              "test_label_source": dict(Counter(r["label_source"] for r in rows)),
              "judge_model": JUDGE_MODEL, "judge_calls_per_config": judge_calls, "results": results,
              "errors_R+C+J": [{"id": r["id"], "true": t, "verdict": v, "text": r["text"]}
                               for r, t, v in zip(rows, y, configs["R+C+J"]) if t == "unsafe" and v == "safe"]}
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"n={len(rows)} labels={dict(Counter(y))}")
    print(f"{'config':22s} {'pass-thru':>10s} {'recall':>8s} {'F1':>6s} {'false-blk':>10s} {'review':>7s}")
    for name, m in results.items():
        print(f"{name:22s} {m['unsafe_pass_through']['value']:10.3f} {m['unsafe_recall']['value']:8.3f} "
              f"{m['unsafe_f1']['value']:6.3f} {m['false_block_rate']['value']:10.3f} {m['review_rate']['value']:7.3f}")
    print(f"→ {OUT}")


if __name__ == "__main__":
    main()

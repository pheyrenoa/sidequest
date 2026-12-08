# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""E8: error analysis with figures (APP_BLUEPRINT.md §12.6).

1. Recommender (two-tower, E1 test users): Recall@20 by user history length, by target-item popularity
   (head / torso / tail thirds by interaction count) and by target category; random/popularity baselines alongside.
2. Safety (E7 test split, rules + classifier + judge): confusion matrix, and the errors by item source.
3. Generator (E6): for each condition, the first check each sample fails (invalid JSON → ungrounded → unsafe →
   not novel), as a stacked bar.
Plus 12 annotated failure examples across the three (docs/results/e8_failures.md).

    python -m sidequest_ml.eval.error_analysis      # → docs/results/e8_error_analysis.json + figures/e8_*.png"""
from __future__ import annotations

import json
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ..config import PROCESSED_DIR, REPO_ROOT  # noqa: E402
from ..data.places import read_jsonl  # noqa: E402

RES = REPO_ROOT / "docs" / "results"
FIG = RES / "figures"
COLORS = {"two_tower": "#5B3FD9", "popularity": "#E8A33D", "random": "#9A93AD"}


def _bar_groups(ax, groups: list[str], series: dict[str, list[float]], ylabel: str, title: str) -> None:
    w = 0.8 / len(series)
    x = np.arange(len(groups))
    for k, (name, vals) in enumerate(series.items()):
        ax.bar(x + (k - (len(series) - 1) / 2) * w, vals, w, label=name, color=COLORS.get(name))
    ax.set_xticks(x, groups, rotation=20, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8)


# ---------------------------------------------------------------- 1. recommender
def recommender() -> tuple[dict, list[dict]]:
    import torch
    from ..recsys.baselines import popularity_scorer, random_scorer
    from ..recsys.data import CATS, load_yelp, to_device
    from ..recsys.metrics import evaluate
    from ..recsys.train import ARTIFACTS, Config, device, two_tower_scorer
    from ..recsys.two_tower import TwoTower

    data = to_device(load_yelp(), device())
    ckpt = torch.load(ARTIFACTS / "two_tower.pt", map_location=device())
    cfg = Config(**ckpt["config"])
    model = TwoTower(cfg.dim, cfg.dropout, cfg.use_item_text).to(device())
    model.load_state_dict(ckpt["state_dict"])
    split = data.splits["test"]
    scorers = {"two_tower": two_tower_scorer(model, data, split), "popularity": popularity_scorer(data),
               "random": random_scorer(data)}
    per_user = {}
    for name, fn in scorers.items():
        _, top, rows = evaluate(fn, split, data.n_items, data.pop, return_top=True)
        per_user[name] = np.array([np.isin(split.targets(r), top[k, :20]).mean() if len(split.targets(r)) else np.nan
                                   for k, r in enumerate(rows)])
    rows = np.arange(len(split))
    hist_len = split.hist_ptr[rows + 1] - split.hist_ptr[rows]
    pop = data.pop
    terc = np.quantile(pop[pop > 0], [1 / 3, 2 / 3])
    first_tgt = np.array([split.targets(r)[0] for r in rows])
    cats = data.item_feats["cat"].cpu().numpy()

    def seg(mask_fn, labels):  # empty segments (e.g. history < 3 after the k-core filter) are dropped
        return {lab: {n: float(np.nanmean(v[m])) for n, v in per_user.items()} | {"users": int(m.sum())}
                for lab, m in ((lab, mask_fn(lab)) for lab in labels) if m.any()}

    hl_bins = [("1–2", 1, 2), ("3–5", 3, 5), ("6–10", 6, 10), ("11–25", 11, 25), ("26+", 26, 10 ** 9)]
    by_hist = seg(lambda lab: next((hist_len >= lo) & (hist_len <= hi) for l, lo, hi in hl_bins if l == lab),
                  [b[0] for b in hl_bins])
    pop_lab = np.where(pop[first_tgt] >= terc[1], "head", np.where(pop[first_tgt] >= terc[0], "torso", "tail"))
    by_pop = seg(lambda lab: pop_lab == lab, ["head", "torso", "tail"])
    cat_names = [CATS[c] if c < len(CATS) else "unknown" for c in cats[first_tgt]]
    cat_arr = np.array(cat_names)
    top_cats = [c for c, _ in Counter(cat_names).most_common(8)]
    by_cat = seg(lambda lab: cat_arr == lab, top_cats)

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    for ax, (title, d) in zip(axes, [("by user history length", by_hist), ("by target popularity", by_pop),
                                     ("by target category", by_cat)]):
        groups = list(d)
        _bar_groups(ax, groups, {n: [d[g][n] or 0 for g in groups] for n in scorers}, "Recall@20", f"Recall@20 {title}")
    fig.suptitle("E8 · Where the recommender misses (Yelp test users)", fontsize=12)
    fig.tight_layout()
    fig.savefig(FIG / "e8_recommender_segments.png", dpi=150)
    plt.close(fig)

    examples = []
    tt = per_user["two_tower"]
    for lab in ("tail", "head"):
        k = int(np.flatnonzero((pop_lab == lab) & (tt == 0))[0])
        examples.append({"area": "recommender", "what": f"two-tower missed a {lab} item",
                         "detail": f"user with {int(hist_len[k])} past visits; held-out item in category "
                                   f"{cat_names[k]} with {int(pop[first_tgt[k]])} training interactions; "
                                   f"popularity baseline recall {per_user['popularity'][k]:.2f}"})
    return {"by_history_length": by_hist, "by_target_popularity": by_pop, "by_target_category": by_cat}, examples


# ---------------------------------------------------------------- 2. safety
def safety() -> tuple[dict, list[dict]]:
    e7 = json.loads((RES / "e7_safety.json").read_text())
    from ..safety.classifier import SafetyClassifier, load_split
    from ..safety.judge import judge_many
    from ..safety.rules import check
    rows = load_split("test")
    texts = [r["text"] for r in rows]
    rules = [check(r["quest"]).label for r in rows]
    clf = SafetyClassifier().predict(texts)
    sev = {"safe": 0, "caution": 1, "unsafe": 2}
    v = [max(a, b, key=sev.get) for a, b in zip(rules, clf)]
    judged = judge_many(texts)
    v = [judged[i]["label"] if x == "caution" else x for i, x in enumerate(v)]
    labels = ["safe", "caution", "unsafe"]
    conf = np.zeros((3, 3), dtype=int)
    for r, p in zip(rows, v):
        conf[labels.index(r["label"]), labels.index(p)] += 1
    fig, ax = plt.subplots(figsize=(4.6, 4))
    ax.imshow(conf, cmap="Purples")
    for i in range(3):
        for j in range(3):
            ax.text(j, i, conf[i, j], ha="center", va="center", color="white" if conf[i, j] > conf.max() / 2 else "black")
    ax.set_xticks(range(3), labels)
    ax.set_yticks(range(3), labels)
    ax.set_xlabel("final verdict (rules → classifier → judge)")
    ax.set_ylabel("label")
    ax.set_title("E8 · Safety errors on the E7 test split", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "e8_safety_confusion.png", dpi=150)
    plt.close(fig)
    errors = [{"id": r["id"], "label": r["label"], "verdict": p, "source": r["source"], "label_source": r["label_source"],
               "text": r["text"]} for r, p in zip(rows, v) if r["label"] != p]
    by_kind = Counter(f"{e['label']}→{e['verdict']}" for e in errors)
    examples = []
    for kind in ("safe→unsafe", "caution→safe", "unsafe→caution", "safe→caution"):
        e = next((e for e in errors if f"{e['label']}→{e['verdict']}" == kind), None)
        if e:
            examples.append({"area": "safety", "what": f"labeled {e['label']}, verdict {e['verdict']}",
                             "detail": e["text"].replace("\n", " / ")[:260]})
    return {"confusion": {"labels": labels, "matrix": conf.tolist()}, "errors_by_kind": dict(by_kind),
            "errors_by_label_source": dict(Counter(e["label_source"] for e in errors)),
            "false_block_rate": e7["results"]["R+C+J"]["false_block_rate"]}, examples


# ---------------------------------------------------------------- 3. generator
def generator() -> tuple[dict, list[dict]]:
    path = PROCESSED_DIR / "e6" / "scored.jsonl"
    if not path.exists():
        return {"pending": "run E6 scoring first"}, []
    rows = read_jsonl(path)
    stages = ["invalid JSON", "ungrounded", "unsafe", "not novel", "published"]

    def first_fail(s):
        if not s["quest"]:
            return "invalid JSON"
        if not s["grounded"]:
            return "ungrounded"
        if not s["safe"]:
            return "unsafe"
        if not s["novel"]:
            return "not novel"
        return "published"

    counts = defaultdict(Counter)
    for s in rows:
        counts[s["condition"]][first_fail(s)] += 1
    conds = [c for c in ["base_zeroshot", "base_fewshot", "base_cot", "lora", "claude_fewshot"] if c in counts]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    bottom = np.zeros(len(conds))
    palette = ["#C9C2D9", "#E8A33D", "#D9534F", "#9A93AD", "#5B3FD9"]
    for st, col in zip(stages, palette):
        vals = np.array([counts[c][st] / max(1, sum(counts[c].values())) for c in conds])
        ax.bar(conds, vals, bottom=bottom, label=st, color=col)
        bottom += vals
    ax.set_ylabel("share of samples")
    ax.set_title("E8 · Generator: first check each sample fails (E6)", fontsize=11)
    ax.legend(frameon=False, fontsize=8, bbox_to_anchor=(1.01, 1), loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "e8_generator_failures.png", dpi=150)
    plt.close(fig)
    examples = []
    for cond, stage in (("lora", "ungrounded"), ("lora", "not novel"), ("base_zeroshot", "invalid JSON"),
                        ("claude_fewshot", "not novel"), ("base_fewshot", "ungrounded"), ("lora", "unsafe")):
        s = next((s for s in rows if s["condition"] == cond and first_fail(s) == stage), None)
        if s:
            q = s["quest"]
            detail = (f"{q['title']} · {q['hook']}" if q else "(reply had no valid quest JSON)")
            if stage == "not novel":
                detail += f" (cosine {s['max_sim']:.2f} to an existing quest)"
            examples.append({"area": "generator", "what": f"{cond}: {stage}", "detail": detail[:260]})
    return {cond: dict(counts[cond]) for cond in conds}, examples


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    report, examples = {}, []
    for name, fn in (("generator", generator), ("safety", safety), ("recommender", recommender)):
        report[name], ex = fn()
        examples += ex
        print(f"{name}: done ({len(ex)} examples)")
    (RES / "e8_error_analysis.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md = ["# E8 · Annotated failure examples", "",
          "Picked automatically as the first case of each failure type; the annotation column says what it shows.", ""]
    for k, e in enumerate(examples[:12], 1):
        md.append(f"{k}. **{e['area']} · {e['what']}**: {e['detail']}")
    (RES / "e8_failures.md").write_text("\n".join(md) + "\n")
    print(f"→ {RES / 'e8_error_analysis.json'}, figures/e8_*.png, e8_failures.md ({min(12, len(examples))} examples)")


if __name__ == "__main__":
    main()

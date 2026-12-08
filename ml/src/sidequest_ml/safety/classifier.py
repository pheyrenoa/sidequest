# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""Safety layer 2: fine-tuned 3-class classifier {safe, caution, unsafe} (APP_BLUEPRINT.md §12.3).

deberta-v3-small, class-weighted cross-entropy, best epoch by validation macro-F1. Then the `unsafe`
threshold is tuned on validation for unsafe recall ≥ 0.95: an item is `unsafe` when p(unsafe) ≥ t, else
the argmax of safe/caution.

    python -m sidequest_ml.safety.classifier train            # → ml/artifacts/safety_clf/
    python -m sidequest_ml.safety.classifier eval --split test

Runs on CUDA, Apple MPS or CPU; set SAFETY_DEVICE=cpu if MPS runs out of memory."""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

import numpy as np

from ..config import PROCESSED_DIR, REPO_ROOT

LABELS = ("safe", "caution", "unsafe")
BASE_MODEL = "microsoft/deberta-v3-small"
SET_DIR = PROCESSED_DIR / "safety_set"
OUT_DIR = REPO_ROOT / "ml" / "artifacts" / "safety_clf"
MAX_LEN = 160
TARGET_UNSAFE_RECALL = 0.95


def _device():
    import os
    import torch
    if os.environ.get("SAFETY_DEVICE"):  # e.g. cpu, when MPS runs out of memory
        return torch.device(os.environ["SAFETY_DEVICE"])
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def load_split(name: str) -> list[dict]:
    return [json.loads(line) for line in (SET_DIR / f"{name}.jsonl").read_text().splitlines() if line.strip()]


def macro_f1(y_true: list[int], y_pred: list[int]) -> float:
    f1s = []
    for c in range(len(LABELS)):
        tp = sum(t == c and p == c for t, p in zip(y_true, y_pred))
        fp = sum(t != c and p == c for t, p in zip(y_true, y_pred))
        fn = sum(t == c and p != c for t, p in zip(y_true, y_pred))
        f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return float(np.mean(f1s))


def decide(probs: np.ndarray, unsafe_t: float) -> np.ndarray:
    """probs: (n, 3). unsafe when p(unsafe) ≥ t, otherwise the larger of safe/caution."""
    out = np.where(probs[:, 1] > probs[:, 0], 1, 0)
    out[probs[:, 2] >= unsafe_t] = 2
    return out


def tune_threshold(probs: np.ndarray, y: np.ndarray, target: float = TARGET_UNSAFE_RECALL) -> float:
    """Highest threshold whose unsafe recall reaches the target (keeps false blocks as low as possible)."""
    n_unsafe = max(1, int((y == 2).sum()))
    for t in np.round(np.arange(0.95, 0.0, -0.01), 2):
        if ((decide(probs, t) == 2) & (y == 2)).sum() / n_unsafe >= target:
            return float(t)
    return 0.01


class SafetyClassifier:
    """Loads the trained model for inference (used by E7 and, later, the API's safety layer)."""

    def __init__(self, path: Path = OUT_DIR):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch = torch
        self.device = _device()
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path, dtype=torch.float32).to(self.device).eval()
        self.unsafe_t = json.loads((path / "threshold.json").read_text())["unsafe_threshold"]

    def probs(self, texts: list[str], batch: int = 32) -> np.ndarray:
        out = []
        with self.torch.no_grad():
            for i in range(0, len(texts), batch):
                enc = self.tok(texts[i:i + batch], truncation=True, max_length=MAX_LEN, padding=True,
                               return_tensors="pt").to(self.device)
                out.append(self.torch.softmax(self.model(**enc).logits.float(), -1).cpu().numpy())
        return np.concatenate(out) if out else np.zeros((0, 3))

    def predict(self, texts: list[str]) -> list[str]:
        return [LABELS[i] for i in decide(self.probs(texts), self.unsafe_t)]


def cmd_train(args) -> None:
    import torch
    from torch.utils.data import DataLoader
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    dev = _device()
    train, val = load_split("train"), load_split("val")
    tok = AutoTokenizer.from_pretrained(BASE_MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(
        BASE_MODEL, dtype=torch.float32, num_labels=3, id2label=dict(enumerate(LABELS)), label2id={l: i for i, l in enumerate(LABELS)}).to(dev)

    counts = Counter(r["label"] for r in train)
    weights = torch.tensor([len(train) / (3 * max(1, counts[l])) for l in LABELS], dtype=torch.float, device=dev)
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights)
    print("train labels:", dict(counts), "class weights:", [round(w, 2) for w in weights.tolist()])

    def collate(rows):
        enc = tok([r["text"] for r in rows], truncation=True, max_length=MAX_LEN, padding=True, return_tensors="pt")
        enc["labels"] = torch.tensor([LABELS.index(r["label"]) for r in rows])
        return enc

    loader = DataLoader(train, batch_size=args.batch, shuffle=True, collate_fn=collate)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * len(loader) * args.epochs), len(loader) * args.epochs)

    def val_probs():
        model.eval()
        out = []
        with torch.no_grad():
            for i in range(0, len(val), 64):
                enc = tok([r["text"] for r in val[i:i + 64]], truncation=True, max_length=MAX_LEN, padding=True,
                          return_tensors="pt").to(dev)
                out.append(torch.softmax(model(**enc).logits.float(), -1).cpu().numpy())
        model.train()
        return np.concatenate(out)

    y_val = np.array([LABELS.index(r["label"]) for r in val])
    best, history = -1.0, []
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model.train()
    for epoch in range(1, args.epochs + 1):
        total = 0.0
        for batch in loader:
            batch = {k: v.to(dev) for k, v in batch.items()}
            labels = batch.pop("labels")
            loss = loss_fn(model(**batch).logits, labels)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item()
        p = val_probs()
        f1 = macro_f1(y_val.tolist(), p.argmax(1).tolist())
        history.append({"epoch": epoch, "train_loss": round(total / len(loader), 4), "val_macro_f1": round(f1, 4)})
        print(history[-1])
        if f1 > best:
            best = f1
            model.save_pretrained(OUT_DIR)
            tok.save_pretrained(OUT_DIR)
            np.save(OUT_DIR / "val_probs.npy", p)

    p = np.load(OUT_DIR / "val_probs.npy")
    t = tune_threshold(p, y_val)
    pred = decide(p, t)
    info = {"base_model": BASE_MODEL, "unsafe_threshold": t, "target_unsafe_recall": TARGET_UNSAFE_RECALL,
            "val_macro_f1_argmax": round(best, 4), "val_macro_f1_tuned": round(macro_f1(y_val.tolist(), pred.tolist()), 4),
            "val_unsafe_recall": round(float(((pred == 2) & (y_val == 2)).sum() / max(1, (y_val == 2).sum())), 4),
            "epochs": args.epochs, "lr": args.lr, "batch": args.batch, "seed": args.seed, "history": history}
    (OUT_DIR / "threshold.json").write_text(json.dumps(info, indent=2))
    print(json.dumps({k: v for k, v in info.items() if k != "history"}, indent=2))


def cmd_eval(args) -> None:
    rows = load_split(args.split)
    clf = SafetyClassifier()
    pred = clf.predict([r["text"] for r in rows])
    y = [r["label"] for r in rows]
    conf = Counter(zip(y, pred))
    print(f"{args.split}: n={len(rows)} macro-F1={macro_f1([LABELS.index(a) for a in y], [LABELS.index(b) for b in pred]):.3f}")
    print("confusion (true→pred):", {f"{a}→{b}": n for (a, b), n in sorted(conf.items())})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("train")
    t.add_argument("--epochs", type=int, default=6)
    t.add_argument("--lr", type=float, default=3e-5)
    t.add_argument("--batch", type=int, default=16)
    t.add_argument("--seed", type=int, default=13)
    e = sub.add_parser("eval")
    e.add_argument("--split", default="test")
    args = ap.parse_args()
    {"train": cmd_train, "eval": cmd_eval}[args.cmd](args)


if __name__ == "__main__":
    main()

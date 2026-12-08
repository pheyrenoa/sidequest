# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""LoRA SFT for the quest generator (APP_BLUEPRINT.md §12.4). Runs on one free GPU (Kaggle/Colab T4, 16 GB).

Base: Qwen2.5-1.5B-Instruct. LoRA r=16, alpha=32, dropout 0.05 on q/k/v/o projections; 3 epochs; lr 2e-4 with
cosine decay and 5% warmup; loss only on the assistant answer (the quest JSON), not on the prompt.
Best epoch by validation loss; writes the adapter (~20 MB) plus train/val loss curves.

    pip install -q peft            # transformers, torch, accelerate are preinstalled on Kaggle/Colab
    python sft_generator.py --data /path/to/sft --out /path/to/adapter

`--data` holds train.jsonl and val.jsonl from `python -m sidequest_ml.generator.sft_data`."""
from __future__ import annotations

import argparse
import os
import json
import math
import random
import time
from pathlib import Path

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, get_cosine_schedule_with_warmup

BASE = "Qwen/Qwen2.5-1.5B-Instruct"
MAX_LEN = 2048  # longest D4 example is ~1,700 tokens; longer ones are skipped, never cut


def load(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def encode(tok, messages: list[dict]) -> dict:
    """Token ids for the whole chat; labels are -100 everywhere except the assistant answer."""
    prompt_ids = tok.apply_chat_template(messages[:-1], add_generation_prompt=True, tokenize=True)
    full_ids = tok.apply_chat_template(messages, tokenize=True)
    if hasattr(prompt_ids, "input_ids"):  # some tokenizer versions return a BatchEncoding
        prompt_ids, full_ids = prompt_ids["input_ids"], full_ids["input_ids"]
    if len(full_ids) > MAX_LEN:  # cutting would drop the answer, the only part with a loss
        return None
    labels = [-100] * len(prompt_ids) + full_ids[len(prompt_ids):]
    return {"input_ids": full_ids, "labels": labels}


def batches(rows: list[dict], size: int, pad_id: int, shuffle: bool, rng: random.Random):
    idx = list(range(len(rows)))
    if shuffle:
        rng.shuffle(idx)
    for i in range(0, len(idx), size):
        chunk = [rows[j] for j in idx[i:i + size]]
        n = max(len(r["input_ids"]) for r in chunk)
        ids = torch.full((len(chunk), n), pad_id)
        lab = torch.full((len(chunk), n), -100)
        att = torch.zeros((len(chunk), n), dtype=torch.long)
        for k, r in enumerate(chunk):
            L = len(r["input_ids"])
            ids[k, :L] = torch.tensor(r["input_ids"])
            lab[k, :L] = torch.tensor(r["labels"])
            att[k, :L] = 1
        yield ids, lab, att


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--batch", type=int, default=1)  # 1 × 16 accumulation fits a 16 GB T4
    ap.add_argument("--grad-accum", type=int, default=16)
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tok = AutoTokenizer.from_pretrained(BASE)
    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    train = [e for r in load(data / "train.jsonl") if (e := encode(tok, r["messages"]))]
    val = [e for r in load(data / "val.jsonl") if (e := encode(tok, r["messages"]))]
    print(f"train {len(train)} / val {len(val)} examples; max tokens {max(len(r['input_ids']) for r in train)}")

    dtype = torch.bfloat16 if torch.cuda.is_available() and torch.cuda.is_bf16_supported() else torch.float16
    model = AutoModelForCausalLM.from_pretrained(BASE, dtype=dtype, device_map="auto")
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]))
    model.print_trainable_parameters()
    dev = next(model.parameters()).device
    for p in model.parameters():  # LoRA weights in fp32 for stable fp16 training
        if p.requires_grad:
            p.data = p.data.float()

    steps_per_epoch = math.ceil(len(train) / (args.batch * args.grad_accum))
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr, weight_decay=0.0)
    sched = get_cosine_schedule_with_warmup(opt, max(1, int(0.05 * steps_per_epoch * args.epochs)),
                                            steps_per_epoch * args.epochs)
    scaler = torch.amp.GradScaler(enabled=dtype == torch.float16)

    def val_loss() -> float:
        model.eval()
        tot, n = 0.0, 0
        with torch.no_grad():
            for ids, lab, att in batches(val, args.batch, pad_id, False, rng):
                with torch.autocast("cuda", dtype=dtype):
                    loss = model(input_ids=ids.to(dev), attention_mask=att.to(dev), labels=lab.to(dev)).loss
                tot += loss.item() * len(ids)
                n += len(ids)
        model.train()
        return tot / max(1, n)

    history, best = [{"epoch": 0, "val_loss": round(val_loss(), 4)}], float("inf")
    print(history[-1])
    t0 = time.time()
    model.train()
    for epoch in range(1, args.epochs + 1):
        run, k = 0.0, 0
        for step, (ids, lab, att) in enumerate(batches(train, args.batch, pad_id, True, rng), 1):
            with torch.autocast("cuda", dtype=dtype):
                loss = model(input_ids=ids.to(dev), attention_mask=att.to(dev), labels=lab.to(dev)).loss
            scaler.scale(loss / args.grad_accum).backward()
            run, k = run + loss.item(), k + 1
            if step % args.grad_accum == 0:
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
                scaler.step(opt)
                scaler.update()
                opt.zero_grad()
                sched.step()
        vl = val_loss()
        history.append({"epoch": epoch, "train_loss": round(run / k, 4), "val_loss": round(vl, 4),
                        "minutes": round((time.time() - t0) / 60, 1)})
        print(history[-1])
        if vl < best:
            best = vl
            model.save_pretrained(out)
            tok.save_pretrained(out)
    (out / "training_log.json").write_text(json.dumps(
        {"base": BASE, "lora": {"r": 16, "alpha": 32, "dropout": 0.05, "targets": "q,k,v,o"},
         "epochs": args.epochs, "lr": args.lr, "effective_batch": args.batch * args.grad_accum,
         "best_val_loss": round(best, 4), "history": history}, indent=2))
    print(f"best val loss {best:.4f}; adapter → {out}")


if __name__ == "__main__":
    main()

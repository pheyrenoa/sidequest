# AI-assisted: Claude Code (Opus 5.5) wrote this file; reviewed by Phey.
"""E6 generation on a GPU (Kaggle/Colab T4): the four local-model conditions (zero-shot, few-shot, chain-of-thought, LoRA).

  base_zeroshot   Qwen2.5-1.5B-Instruct, D4 prompt without the style examples
  base_fewshot    the same base model, full D4 prompt (2 style examples)
  base_cot        full D4 prompt + "write a short plan first, then the JSON"
  lora            base + the SFT adapter, full D4 prompt (the format it was trained on)

For each test prompt and condition: 4 samples, temperature 0.8, top-p 0.9. The raw text is saved; parsing,
validation and every metric happen later on the Mac (`python -m sidequest_ml.generator.e6 score`).

    pip install -q peft
    python e6_generate.py --test sft/test.jsonl --adapter adapter --out e6_local.jsonl"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

BASE = "Qwen/Qwen2.5-1.5B-Instruct"
COT = ("\n\nFirst write a short plan inside <plan>...</plan>: what the place is known for, which detail from the "
       "context makes the quest specific, and how it differs from the existing quests. Then write the quest JSON.")


def variants(messages: list[dict]) -> dict[str, list[dict]]:
    system, user = messages[0], messages[1]
    no_style = re.sub(r"\n\nStyle examples \(match the voice, not the content\):\n.*\Z", "", user["content"], flags=re.S)
    return {"base_zeroshot": [system, {"role": "user", "content": no_style}],
            "base_fewshot": [system, user],
            "base_cot": [system, {"role": "user", "content": user["content"] + COT}],
            "lora": [system, user]}


def generate(model, tok, messages: list[dict], n: int, max_new: int) -> tuple[list[str], float]:
    text = tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
    enc = tok(text, return_tensors="pt").to(model.device)
    t0 = time.time()
    with torch.no_grad():
        out = model.generate(**enc, do_sample=True, temperature=0.8, top_p=0.9, max_new_tokens=max_new,
                             num_return_sequences=n, pad_token_id=tok.pad_token_id or tok.eos_token_id)
    secs = time.time() - t0
    return [tok.decode(o[enc["input_ids"].shape[1]:], skip_special_tokens=True) for o in out], secs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", required=True)
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=4)
    args = ap.parse_args()
    rows = [json.loads(l) for l in Path(args.test).read_text().splitlines() if l.strip()]
    tok = AutoTokenizer.from_pretrained(BASE)
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    model = AutoModelForCausalLM.from_pretrained(BASE, dtype=dtype, device_map="auto").eval()
    out = Path(args.out)
    done = {(r["id"], r["condition"]) for r in map(json.loads, out.read_text().splitlines())} if out.exists() else set()

    def run(conditions: list[str], m) -> None:
        with out.open("a") as f:
            for i, row in enumerate(rows):
                for cond in conditions:
                    if (row["id"], cond) in done:
                        continue
                    texts, secs = generate(m, tok, variants(row["messages"])[cond], args.n,
                                           700 if cond == "base_cot" else 400)
                    f.write(json.dumps({"id": row["id"], "condition": cond, "samples": texts, "seconds": round(secs, 2)},
                                       ensure_ascii=False) + "\n")
                    f.flush()
                print(f"{conditions} {i + 1}/{len(rows)}", flush=True)

    run(["base_zeroshot", "base_fewshot", "base_cot"], model)
    from peft import PeftModel
    run(["lora"], PeftModel.from_pretrained(model, args.adapter).eval())
    print(f"done → {out}")


if __name__ == "__main__":
    main()

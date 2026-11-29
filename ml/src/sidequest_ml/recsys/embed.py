# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Frozen sentence embeddings for item text (384-d), cached to disk.

Default model: all-MiniLM-L6-v2. The embedder comparison (E5, Phase 3) may pick a different 384-d model;
re-run with --model and the cache key changes automatically."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def _device() -> str:
    import torch
    return "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"


def embed_texts(texts: list[str], cache_dir: Path, model_name: str = DEFAULT_MODEL, batch_size: int = 256) -> np.ndarray:
    """Returns float32 (n, dim), L2-normalized. Cached by a hash of the model name + texts."""
    key = hashlib.sha1((model_name + "\n" + "\n".join(texts)).encode()).hexdigest()[:16]
    path = cache_dir / f"text_emb_{key}.npy"
    if path.exists():
        return np.load(path)
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(model_name, device=_device())
    emb = model.encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=True,
                       convert_to_numpy=True).astype(np.float32)
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.save(path, emb)
    return emb

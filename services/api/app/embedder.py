# AI-assisted: Claude Code; reviewed/modified by Phey.
"""MiniLM text embeddings via ONNX (fastembed), so the API needs no torch. Same model as the catalog
(sentence-transformers/all-MiniLM-L6-v2); tests/test_embedder.py checks it reproduces the catalog's torch
embeddings (cosine ≥ 0.999; measured 0.9999992). The model (~90 MB) downloads into cache_dir on first use;
the Render build step pre-downloads it."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class Embedder:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding
                self._model = TextEmbedding(MODEL, cache_dir=str(self.cache_dir))
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        """(n, 384) float32, L2-normalized."""
        e = np.array(list(self._load().embed(texts)), dtype=np.float32)
        return e / np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-12)


if __name__ == "__main__":  # build step: python -m app.embedder (pre-downloads the model)
    from .config import get_settings
    print(Embedder(get_settings().fastembed_cache_dir).embed(["warm up"]).shape)

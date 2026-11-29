"""Embedding provider interface.

* `GeminiEmbedder` — gemini-embedding-001 (free tier: 1,000 texts/day, too few for 5,000 schemes).
* `E5Embedder`     — intfloat/multilingual-e5-small (384 dims, Hindi + English), free:
                     sentence-transformers where installed (bulk ingestion), else the int8 ONNX copy
                     in-process (the API on Vercel: onnxruntime + tokenizers, model fetched from the
                     public HF repo at cold start; cosine 0.997 vs torch), or EMBED_URL if set.
* `HashEmbedder`   — offline runs and tests.
"""
from __future__ import annotations

import hashlib
import math
import re
import time
from typing import List, Optional

import httpx

from backend.core.config import Settings, get_settings
from backend.core.usage import record_usage

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class EmbeddingQuotaExceeded(Exception):
    """The embedding API refused for quota reasons and waiting isn't worth it (daily cap, or a live query)."""


class Embedder:
    name = "base"
    dim = 768

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        raise NotImplementedError

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]


class GeminiEmbedder(Embedder):
    name = "gemini"
    batch_size = 50   # texts per batchEmbedContents call (API max 100)

    def __init__(self, api_key: str, model: str, dim: int, texts_per_minute: Optional[int] = None):
        import os
        self.api_key = api_key
        self.model = model
        self.dim = dim
        # Free tier counts every text in a batch against ~100/minute: pace below that.
        self.texts_per_minute = texts_per_minute or int(os.environ.get("EMBED_TEXTS_PER_MINUTE", "90"))
        self._sent: List[tuple] = []  # (timestamp, n_texts)
        self.client = httpx.Client(timeout=60.0, headers={"x-goog-api-key": api_key})

    def _batch(self, texts: List[str], task: str, wait: bool = True) -> List[List[float]]:
        url = f"{GEMINI_BASE}/models/{self.model}:batchEmbedContents"
        body = {"requests": [{
            "model": f"models/{self.model}",
            "content": {"parts": [{"text": t[:8000]}]},
            "taskType": task,
            "outputDimensionality": self.dim,
        } for t in texts]}
        for attempt in range(8):
            self._pace(len(texts))
            r = self.client.post(url, json=body)
            if r.status_code == 429:
                delay = _retry_delay(r, default=min(60, 5 * 2 ** attempt))
                # Per-minute limit: wait it out (batch jobs only). Daily cap or a live query: give up now.
                if not wait or delay > 90:
                    raise EmbeddingQuotaExceeded(f"embedding quota exceeded (retry in {int(delay)}s)")
                time.sleep(delay)
                continue
            r.raise_for_status()
            record_usage("embed", tokens_in=sum(len(t) // 4 for t in texts), calls=1)
            return [_normalize(e["values"]) for e in r.json()["embeddings"]]
        r.raise_for_status()
        return []

    def _pace(self, n: int) -> None:
        now = time.time()
        self._sent = [(t, k) for t, k in self._sent if now - t < 60]
        used = sum(k for _, k in self._sent)
        if self._sent and used + n > self.texts_per_minute:
            time.sleep(max(0.0, 60 - (now - self._sent[0][0])) + 0.5)
            self._sent = []
        self._sent.append((time.time(), n))

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        out: List[List[float]] = []
        for i in range(0, len(texts), self.batch_size):
            out.extend(self._batch(texts[i:i + self.batch_size], "RETRIEVAL_DOCUMENT"))
        return out

    def embed_query(self, text: str) -> List[float]:
        return self._batch([text], "RETRIEVAL_QUERY", wait=False)[0]  # a user is waiting: never sleep


class E5Embedder(Embedder):
    """multilingual-e5-small. Texts need the "query: " / "passage: " prefixes the model was trained with.

    Uses the local model when sentence-transformers is installed (ingestion, Docker), else POSTs to
    `url` + "/embed" ({"texts": [...], "kind": "query"|"passage"} -> {"embeddings": [[...]]}).
    """
    name = "e5"
    batch_size = 64

    def __init__(self, model: str = "intfloat/multilingual-e5-small", dim: int = 384, url: str = "",
                 token: str = "", prefer_local: Optional[bool] = None) -> None:
        import os
        self.model_name, self.dim, self.url, self.token = model, dim, url.rstrip("/"), token
        self._model = None
        self._onnx: Optional["OnnxE5"] = None
        if prefer_local is None:
            prefer_local = not self.url
        backend = os.environ.get("E5_BACKEND", "auto")   # auto | torch | onnx
        if prefer_local and backend in ("auto", "torch"):
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(model, device=_torch_device())
                self._model.max_seq_length = 512   # bounds memory; chunks are shorter anyway
            except Exception:  # noqa: BLE001 - not installed: try ONNX
                self._model = None
        if prefer_local and self._model is None:
            try:
                self._onnx = OnnxE5()
            except Exception:  # noqa: BLE001
                self._onnx = None
        if self._model is None and self._onnx is None and not self.url:
            raise RuntimeError("E5Embedder needs sentence-transformers, onnxruntime + tokenizers, or EMBED_URL")
        self._client = httpx.Client(timeout=30.0)

    def _embed(self, texts: List[str], kind: str) -> List[List[float]]:
        prefixed = [f"{kind}: {t[:2000]}" for t in texts]
        if self._model is not None:
            vecs = self._model.encode(prefixed, batch_size=self.batch_size, normalize_embeddings=True,
                                      show_progress_bar=False)
            record_usage("embed", tokens_in=sum(len(t) // 4 for t in texts), calls=0)
            return [list(map(float, v)) for v in vecs]
        if self._onnx is not None:
            record_usage("embed", tokens_in=sum(len(t) // 4 for t in texts), calls=0)
            return self._onnx.encode(prefixed)
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        r = self._client.post(f"{self.url}/embed", json={"texts": texts, "kind": kind}, headers=headers)
        if r.status_code in (429, 503):
            raise EmbeddingQuotaExceeded(f"embedding service busy ({r.status_code})")
        r.raise_for_status()
        record_usage("embed", tokens_in=sum(len(t) // 4 for t in texts), calls=1)
        return [_normalize(v) for v in r.json()["embeddings"]]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        out: List[List[float]] = []
        step = self.batch_size * (8 if self._model is not None else 1) if self._onnx is None else 16
        for i in range(0, len(texts), step):
            out.extend(self._embed(texts[i:i + step], "passage"))
        return out

    def embed_query(self, text: str) -> List[float]:
        return self._embed([text], "query")[0]


class OnnxE5:
    """multilingual-e5-small, int8 ONNX (Xenova's public export), mean pooling + L2 norm. ~118 MB, CPU."""
    REPO = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/main"
    FILES = {"model.onnx": "onnx/model_quantized.onnx", "tokenizer.json": "tokenizer.json"}

    def __init__(self, cache_dir: Optional[str] = None) -> None:
        import os
        import onnxruntime as ort
        from tokenizers import Tokenizer
        cache_dir = cache_dir or os.environ.get("E5_ONNX_DIR", os.path.join("/tmp", "e5-small-onnx"))
        os.makedirs(cache_dir, exist_ok=True)
        paths = {}
        for name, remote in self.FILES.items():
            path = os.path.join(cache_dir, name)
            if not os.path.exists(path):
                tmp = path + ".part"
                with httpx.stream("GET", f"{self.REPO}/{remote}", follow_redirects=True, timeout=120.0) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as fh:
                        for block in r.iter_bytes(1 << 20):
                            fh.write(block)
                os.replace(tmp, path)
            paths[name] = path
        self.tok = Tokenizer.from_file(paths["tokenizer.json"])
        self.tok.enable_truncation(512)
        self.tok.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = int(os.environ.get("E5_THREADS", "2"))
        self.sess = ort.InferenceSession(paths["model.onnx"], opts, providers=["CPUExecutionProvider"])
        self._needs_types = "token_type_ids" in [i.name for i in self.sess.get_inputs()]

    def encode(self, texts: List[str]) -> List[List[float]]:
        import numpy as np
        enc = self.tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask}
        if self._needs_types:
            feeds["token_type_ids"] = np.zeros_like(ids)
        out = self.sess.run(None, feeds)[0]
        v = (out * mask[..., None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
        return [list(map(float, row)) for row in v]


def _torch_device() -> str:
    """E5_DEVICE=cpu|mps|cuda; default cpu (a laptop GPU shared with other apps runs out of memory)."""
    import os
    want = os.environ.get("E5_DEVICE", "cpu")
    if want == "cpu":
        return "cpu"
    try:
        import torch
        if want == "cuda" and torch.cuda.is_available():
            return "cuda"
        if want == "mps" and torch.backends.mps.is_available():
            return "mps"
    except Exception:  # noqa: BLE001
        pass
    return "cpu"


_TOKEN = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)


class HashEmbedder(Embedder):
    """Deterministic feature-hashing embedder (words + character trigrams). No network, no model.

    Good enough to exercise the pipeline and CI eval; not a substitute for a real model.
    """
    name = "hash"

    def __init__(self, dim: int = 768):
        self.dim = dim

    def _vec(self, text: str) -> List[float]:
        v = [0.0] * self.dim
        words = [w.lower() for w in _TOKEN.findall(text)]
        feats = list(words)
        for w in words:
            padded = f"#{w}#"
            feats.extend(padded[i:i + 3] for i in range(max(len(padded) - 2, 1)))
        for f in feats:
            h = int(hashlib.md5(f.encode("utf-8")).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        return _normalize(v)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._vec(t) for t in texts]


def _retry_delay(r: "httpx.Response", default: float) -> float:
    """Seconds from Google's RetryInfo ("46s"), else `default`."""
    try:
        for det in r.json().get("error", {}).get("details", []):
            if "retryDelay" in det:
                return float(str(det["retryDelay"]).rstrip("s")) + 1
    except Exception:  # noqa: BLE001
        pass
    return default


def _normalize(v: List[float]) -> List[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


_embedder: Optional[Embedder] = None


def get_embedder(settings: Optional[Settings] = None) -> Embedder:
    global _embedder
    if _embedder is None:
        s = settings or get_settings()
        if s.embed_provider == "e5":
            _embedder = E5Embedder(s.embed_model, s.embed_dim, url=s.embed_url, token=s.embed_token)
        elif s.embed_provider == "gemini" and s.gemini_api_key:
            _embedder = GeminiEmbedder(s.gemini_api_key, s.embed_model, s.embed_dim)
        else:
            _embedder = HashEmbedder(s.embed_dim)
    return _embedder


def set_embedder(e: Optional[Embedder]) -> None:
    global _embedder
    _embedder = e

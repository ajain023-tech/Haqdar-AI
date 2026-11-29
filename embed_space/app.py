"""Query-time models for Haqdar AI on a free Hugging Face Space (Gradio SDK, CPU Basic).

FastAPI routes /embed and /rerank, with a tiny Gradio page mounted at / so the Space shows something.
"""
import math
import os
import threading
import time
from typing import List, Literal

import gradio as gr
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sentence_transformers import CrossEncoder, SentenceTransformer

EMBED_MODEL = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-small")
RERANKER_MODEL = os.environ.get("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")
TOKEN = os.environ.get("EMBED_TOKEN", "") or os.environ.get("RERANKER_TOKEN", "")

embedder = SentenceTransformer(EMBED_MODEL, device="cpu")
_reranker = None
_lock = threading.Lock()


def reranker():
    global _reranker
    if _reranker is None and RERANKER_MODEL:
        with _lock:
            if _reranker is None:
                _reranker = CrossEncoder(RERANKER_MODEL, max_length=512, device="cpu")
    return _reranker


def _auth(authorization: str) -> None:
    if TOKEN and authorization != f"Bearer {TOKEN}":
        raise HTTPException(401, "bad token")


class EmbedRequest(BaseModel):
    texts: List[str] = Field(..., min_length=1, max_length=128)
    kind: Literal["query", "passage"] = "query"


class RerankRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    documents: List[str] = Field(..., min_length=1, max_length=50)


api = FastAPI(title="Haqdar models")


@api.get("/health")
def health():
    return {"status": "ok", "embed_model": EMBED_MODEL, "reranker": RERANKER_MODEL or None}


@api.post("/embed")
def embed(req: EmbedRequest, authorization: str = Header("")):
    _auth(authorization)
    t0 = time.perf_counter()
    vecs = embedder.encode([f"{req.kind}: {t[:2000]}" for t in req.texts], normalize_embeddings=True,
                           batch_size=32, show_progress_bar=False)
    return {"embeddings": [list(map(float, v)) for v in vecs], "model": EMBED_MODEL,
            "ms": round((time.perf_counter() - t0) * 1000, 1)}


@api.post("/rerank")
def rerank(req: RerankRequest, authorization: str = Header("")):
    _auth(authorization)
    model = reranker()
    if model is None:
        raise HTTPException(503, "reranker disabled")
    t0 = time.perf_counter()
    scores = [float(s) for s in model.predict([(req.query, d[:2000]) for d in req.documents], batch_size=16)]
    if scores and (min(scores) < 0 or max(scores) > 1):
        scores = [1 / (1 + math.exp(-s)) for s in scores]
    return {"scores": scores, "model": RERANKER_MODEL, "ms": round((time.perf_counter() - t0) * 1000, 1)}


def _demo(text: str) -> str:
    v = embedder.encode([f"query: {text}"], normalize_embeddings=True)[0]
    return f"{len(v)} dims: " + ", ".join(f"{x:.3f}" for x in v[:8]) + " ..."


demo = gr.Interface(_demo, gr.Textbox(label="Query"), gr.Textbox(label="Embedding"),
                    title="Haqdar models", description="POST /embed and /rerank for the Haqdar AI API.")
app = gr.mount_gradio_app(api, demo, path="/")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=7860)

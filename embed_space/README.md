---
title: Haqdar Models
emoji: 🔎
colorFrom: green
colorTo: blue
sdk: gradio
sdk_version: 5.9.1
app_file: app.py
pinned: false
license: apache-2.0
---

Query-time models for Haqdar AI. Note (29 Nov 2026): Hugging Face now needs PRO to host Gradio and Docker
Spaces, even on CPU Basic. The API therefore embeds queries in-process with the int8 ONNX copy of the same
model (`E5_BACKEND=onnx`, free); this Space is only needed if you have PRO or host it elsewhere.

* `POST /embed  {"texts": [str], "kind": "query" | "passage"}` -> `{"embeddings": [[float x 384]]}`
  (intfloat/multilingual-e5-small, normalised; must match the model used to embed the documents)
* `POST /rerank {"query": str, "documents": [str]}` -> `{"scores": [0..1]}` (BAAI/bge-reranker-v2-m3,
  loaded on first use; set `RERANKER_MODEL=` to an empty string to turn it off)

Optional auth: Space secret `EMBED_TOKEN`, sent as `Authorization: Bearer <token>`.

Deploy: create a Gradio Space, push this folder, then set `EMBED_PROVIDER=e5` and
`EMBED_URL=https://<user>-<space>.hf.space` on the API (and `RERANKER_URL` to the same URL for reranking).
The free hardware sleeps after 48 h without traffic; the repo's keep-warm workflow pings it.

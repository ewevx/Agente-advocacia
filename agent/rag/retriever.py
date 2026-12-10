"""Top-k passages by cosine similarity over the in-memory index."""

import json
from pathlib import Path

import numpy as np

from agent.llm.schemas import Chunk
from agent.rag import model
from agent.rag.embedder import Embedder

INDEX_DIR = Path(__file__).resolve().parent / "index"
TOP_K = 3


class Retriever:
    def __init__(
        self, embedder: Embedder, index_dir: Path = INDEX_DIR, revision: str = model.REVISION
    ):
        meta = json.loads((index_dir / "index.json").read_text(encoding="utf-8"))
        if meta["revision"] != revision:
            raise ValueError("index built with another model revision: rebuild it")
        self._embedder = embedder
        self._sections = meta["sections"]
        self._vectors = np.load(index_dir / "vectors.npy")

    def __call__(self, text: str, area: str, k: int = TOP_K) -> list[Chunk]:
        """Best first, with scores. A known area searches that area plus "geral"."""
        scores = self._vectors @ self._embedder.embed_query(text)
        allowed = None if area == "indefinida" else {area, "geral"}
        found = []
        for i in np.argsort(-scores, kind="stable"):
            section = self._sections[i]
            if allowed and section["area"] not in allowed:
                continue
            found.append(
                Chunk(
                    id=section["id"],
                    titulo=section["titulo"],
                    texto=section["texto"],
                    score=float(scores[i]),
                )
            )
            if len(found) == k:
                break
        return found

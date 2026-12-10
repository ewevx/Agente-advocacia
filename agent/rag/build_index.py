"""Embed every `##` section of knowledge/ and save the index (versioned in Git).

Run from the repository root:  .venv\\Scripts\\python -m agent.rag.build_index
"""

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from agent.rag import model
from agent.rag.corpus import KNOWLEDGE_DIR, Section, base_hash, load_sections
from agent.rag.embedder import Embedder, OnnxEmbedder
from agent.rag.retriever import INDEX_DIR


def _passage(section: Section) -> str:
    # Title and body together: FAQ titles are the questions themselves.
    return f"{section.titulo}\n{section.texto}"


def build(
    embedder: Embedder,
    knowledge_dir: Path = KNOWLEDGE_DIR,
    index_dir: Path = INDEX_DIR,
    revision: str = model.REVISION,
) -> int:
    sections = load_sections(knowledge_dir)
    vectors = embedder.embed_passages([_passage(s) for s in sections])
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(index_dir / "vectors.npy", vectors.astype(np.float32))
    meta = {
        "base_hash": base_hash(knowledge_dir),
        "model": model.REPO,
        "revision": revision,
        "sections": [asdict(s) for s in sections],
    }
    (index_dir / "index.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    return len(sections)


def main() -> None:
    embedder = OnnxEmbedder()
    too_long = [
        s.id
        for s in load_sections()
        # Passages must never be cut: the tokenizer truncates silently.
        if embedder.passage_tokens(_passage(s)) >= model.MAX_TOKENS
    ]
    if too_long:
        raise SystemExit(f"sections over {model.MAX_TOKENS} tokens, split them: {too_long}")
    print(f"index built: {build(embedder)} sections in {INDEX_DIR}")


if __name__ == "__main__":
    main()

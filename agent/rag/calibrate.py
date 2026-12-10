"""Scores of the real retriever on evals/rag_calibracao.json. Local only: no LLM.

Run from the repository root:  .venv\\Scripts\\python -m agent.rag.calibrate
"""

import json
import sys
from pathlib import Path

from agent.rag.embedder import OnnxEmbedder
from agent.rag.retriever import Retriever

CASES = Path(__file__).resolve().parents[2] / "evals" / "rag_calibracao.json"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    retriever = Retriever(OnnxEmbedder())
    answerable, first = [], 0
    print("respondíveis: id | top1 | trecho certo (posição, score) | top1 id")
    for case in cases["respondiveis"]:
        found = retriever(case["pergunta"], "indefinida", k=100)
        rank, hit = next((n, c) for n, c in enumerate(found, 1) if c.id in case["esperado"])
        first += rank == 1
        answerable.append((found[0].score, case["id"]))
        print(f"{case['id']:7} {found[0].score:.4f} | {rank} {hit.score:.4f} | {found[0].id}")
    others = []
    print("não respondíveis: id | top1 | top1 id")
    for case in cases["nao_respondiveis"]:
        top = retriever(case["pergunta"], "indefinida", k=1)[0]
        others.append((top.score, case["id"]))
        print(f"{case['id']:7} {top.score:.4f} | {top.id}")
    print(f"menor respondível: {min(answerable)[0]:.4f} ({min(answerable)[1]})")
    print(f"maior não respondível: {max(others)[0]:.4f} ({max(others)[1]})")
    print(f"trecho certo em 1º: {first}/{len(answerable)}")


if __name__ == "__main__":
    main()

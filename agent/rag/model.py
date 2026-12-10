"""The pinned embedding model: intfloat/multilingual-e5-small (MIT), int8 ONNX export.

https://huggingface.co/intfloat/multilingual-e5-small
The files are not in Git; `python -m agent.rag.download_model` fetches them.
"""

from pathlib import Path

REPO = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MODEL_DIR = Path(__file__).resolve().parent / "models" / f"multilingual-e5-small-{REVISION[:7]}"
# local name -> (path in the repository, SHA-256 published for that revision)
FILES = {
    "model.onnx": (
        "onnx/model_qint8_avx512_vnni.onnx",
        "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    ),
    # SentencePiece model: a fraction of the memory of tokenizer.json, same token ids.
    "sentencepiece.bpe.model": (
        "sentencepiece.bpe.model",
        "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    ),
}
MAX_TOKENS = 512


def is_downloaded() -> bool:
    return all((MODEL_DIR / name).is_file() for name in FILES)

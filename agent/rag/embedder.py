"""Text to unit vectors. The e5 prefixes are applied here and nowhere else."""

from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np

from agent.rag import model

_QUERY_PREFIX = "query: "
_PASSAGE_PREFIX = "passage: "


class Embedder(ABC):
    def embed_query(self, text: str) -> np.ndarray:
        return self._encode([_QUERY_PREFIX + text])[0]

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._encode([_PASSAGE_PREFIX + text for text in texts])

    @abstractmethod
    def _encode(self, texts: list[str]) -> np.ndarray:
        """One L2-normalised row per text, which already carries its prefix."""


class XlmRobertaTokenizer:
    """XLM-R token ids from the SentencePiece model.

    The model's vocabulary is shifted by one: <s>=0, <pad>=1, </s>=2, <unk>=3, and
    SentencePiece id n becomes n+1 (its <unk>, 0, becomes 3).
    """

    BOS, EOS, UNK, OFFSET = 0, 2, 3, 1

    def __init__(self, path: Path):
        import sentencepiece

        self._sp = sentencepiece.SentencePieceProcessor(model_file=str(path))

    def encode(self, text: str) -> list[int]:
        # A client message over the limit is cut, never an error.
        pieces = self._sp.encode(text, out_type=int)[: model.MAX_TOKENS - 2]
        body = [piece + self.OFFSET if piece else self.UNK for piece in pieces]
        return [self.BOS, *body, self.EOS]


class OnnxEmbedder(Embedder):
    def __init__(self, model_dir: Path = model.MODEL_DIR):
        if not (model_dir / "model.onnx").is_file():
            raise FileNotFoundError(
                "embedding model missing: run python -m agent.rag.download_model"
            )
        import onnxruntime as ort

        options = ort.SessionOptions()
        # Small footprint for the free instance (512 MB, a fraction of a CPU).
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self._session = ort.InferenceSession(
            str(model_dir / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self._inputs = {node.name for node in self._session.get_inputs()}
        self._tokenizer = XlmRobertaTokenizer(model_dir / "sentencepiece.bpe.model")

    def passage_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(_PASSAGE_PREFIX + text))

    def _encode(self, texts: list[str]) -> np.ndarray:
        # One text at a time: no padding, and a few dozen short passages in total.
        return np.stack([self._encode_one(text) for text in texts])

    def _encode_one(self, text: str) -> np.ndarray:
        ids = np.array([self._tokenizer.encode(text)], dtype=np.int64)
        feed = {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "token_type_ids": np.zeros_like(ids),
        }
        hidden = self._session.run(None, {k: v for k, v in feed.items() if k in self._inputs})[0]
        vector = hidden[0].mean(axis=0)  # mean pooling; every position is a real token
        return (vector / np.linalg.norm(vector)).astype(np.float32)

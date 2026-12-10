"""Text normalization for the deterministic triggers (ARQUITETURA.md, section b).

Steps: lowercase, strip accents (NFKD), collapse letters repeated 3+ times
("urgenteee" -> "urgente"), expand chat abbreviations. Words keep the index of
the clause they belong to, so the negation window can stop at punctuation.
"""

import re
import unicodedata
from dataclasses import dataclass

# Chat abbreviations, expanded before matching. Only whole words are replaced.
ABBREVIATIONS = {
    "vc": "voce",
    "vcs": "voces",
    "n": "nao",
    "q": "que",
    "pq": "porque",
    "msg": "mensagem",
    "msgs": "mensagens",
    "amnh": "amanha",
    "kero": "quero",
}

_REPEATED = re.compile(r"([a-z])\1{2,}")
_CLAUSE_BREAK = re.compile(r"[.,;:!?\n()\[\]\"]+")
_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Word:
    text: str
    clause: int  # words in different clauses are split by punctuation


def fold(text: str) -> str:
    """Lowercase and strip accents."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _clean_word(word: str) -> str:
    word = _REPEATED.sub(r"\1", word)
    return ABBREVIATIONS.get(word, word)


def words(text: str) -> list[Word]:
    """Normalized words of `text`, in order, with their clause index."""
    result = []
    for clause, part in enumerate(_CLAUSE_BREAK.split(fold(text))):
        result.extend(Word(_clean_word(w), clause) for w in _WORD.findall(part))
    return result


def normalize(text: str) -> str:
    """The normalized text as one string (for display and for the lexicon check)."""
    return " ".join(w.text for w in words(text))

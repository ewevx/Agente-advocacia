import pytest

from agent.rules.normalize import normalize, words
from agent.rules.triggers import LEXICON


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("URGENTEEE", "urgente"),
        ("Audiência", "audiencia"),
        ("quero morrerrr!!!", "quero morrer"),
        ("vc n sabe pq", "voce nao sabe porque"),
        ("q msg amnh", "que mensagem amanha"),
        ("kero morrer", "quero morrer"),
        ("Não, ñ", "nao nao"),
        ("ELE ME AMEAÇOU", "ele me ameacou"),
        ("carro", "carro"),  # a double letter is kept
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_punctuation_splits_clauses():
    found = [(w.text, w.clause) for w in words("n sei, ele me bateu")]
    assert found == [("nao", 0), ("sei", 0), ("ele", 1), ("me", 1), ("bateu", 1)]


def _words_of(entry):
    return " ".join(w.rstrip("*") for w in entry.split() if not w.startswith("~"))


_ENTRIES = [row.entry for row in LEXICON] + [
    phrase for row in LEXICON if row.unless for phrase in row.unless.after
]


@pytest.mark.parametrize("entry", _ENTRIES)
def test_lexicon_is_already_normalized(entry):
    # Otherwise an entry could never match the normalized text.
    assert normalize(_words_of(entry)) == _words_of(entry)

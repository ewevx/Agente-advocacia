"""parse_name: a name is at most 4 words and not a sentence."""

import pytest

from agent import messages
from agent.nodes.contato import capture_name, parse_name


@pytest.mark.parametrize(
    "text, name",
    [
        ("Maria", "Maria"),
        ("pode me chamar de Zé", "Zé"),
        ("Ana Paula Souza", "Ana Paula Souza"),
        ("Ana Paula de Souza", "Ana Paula de Souza"),  # four words
        ("me chamo João.", "João"),
    ],
)
def test_names_are_accepted(text, name):
    assert parse_name(text) == name


@pytest.mark.parametrize(
    "text",
    [
        "não quero dar meu nome", "sim", "bom dia", "boa tarde", "oi", "olá", "obrigado",
        "obrigada", "tchau", "para você", "pra mim", "mande uma mensagem", "quero marcar",
        "Ana Paula de Souza Lima",  # five words
    ],
)
def test_sentences_are_not_names_and_ask_again(text):
    assert parse_name(text) is None
    assert capture_name(text).reply == messages.NAME_RETRY

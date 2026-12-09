import pytest

from agent import messages
from agent.rules.output_guard import check_output


@pytest.mark.parametrize(
    "text, rule",
    [
        ("A consulta custa R$ 200.", "money"),
        ("São cinco mil reais.", "money"),
        ("Cobramos 2 salários mínimos.", "money"),
        ("Garantimos o resultado.", "promise"),
        ("Há boa chance de êxito.", "promise"),
        ("Você vai ganhar.", "promise"),
        ("Essa demissão não é válida.", "opinion"),
        ("Parece um caso simples.", "opinion"),
        ("Você tem direito a isso.", "opinion"),
        ("Seu CPF é 123.456.789-00.", "cpf"),
        ("Documento 52998224725.", "cpf"),
        ("Veja em https://exemplo.com/x.", "link"),
        ("Veja em exemplo.com.br", "link"),
    ],
)
def test_blocks(text, rule):
    assert rule in check_output(text)


@pytest.mark.parametrize(
    "text",
    [
        "Não posso dar parecer.",
        "A equipe aparece às 8h.",
        "Ligue 190 ou 188.",
        "Telefone (81) 99999-0000 ou 81999990000.",
        "Atendemos de 8h às 18h, de segunda a sexta.",
        "Escreva para contato@exemplo.com.br",
    ],
)
def test_allows(text):
    assert check_output(text) == []


def test_link_from_the_base_is_allowed():
    text = "Veja www.exemplo.com.br."
    assert check_output(text, allowed_links=["www.exemplo.com.br"]) == []


def test_model_text_needs_a_retrieved_source():
    assert "missing_source" in check_output("Ok.", from_model=True, retrieved_ids=["a#b"])
    assert "unknown_source" in check_output(
        "Ok.", from_model=True, sources=["x#y"], retrieved_ids=["a#b"]
    )
    assert check_output("Ok.", from_model=True, sources=["a#b"], retrieved_ids=["a#b"]) == []


@pytest.mark.parametrize("name", [n for n in dir(messages) if n.isupper() and n[0] != "_"])
def test_every_fixed_message_passes(name):
    assert check_output(getattr(messages, name)) == []

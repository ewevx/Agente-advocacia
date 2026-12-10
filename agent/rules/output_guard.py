"""Last check on every reply (ARQUITETURA.md, section b)."""

import re
import unicodedata
from collections.abc import Collection

# What a promise would be about.
_OUTCOME = r"(vitoria|resultado|exito|ganho|sucesso|indenizacao|causa|ganhar|vencer)\b"
_FORBIDDEN = {
    "money": (
        r"r\$",
        r"(\d|\b(um|dois|tres|cinco|dez|vinte|cinquenta|cem|cento|duzentos|quinhentos|mil|"
        r"milhao|milhoes))\s+(de\s+)?(reais\b|salarios? minimos?\b)",
    ),
    "promise": (
        # "garantir" only as a promise: "Fundo de Garantia" and "garantia provisoria" pass.
        r"\bgarant(o|imos|irei|iremos)\b",
        r"\b(vou|vamos|iremos|posso|podemos|consigo|conseguimos) (te |lhe )?garantir\b",
        r"\b(escritorio|equipe|advogad[oa]s?|dra?|a gente|nos)\b\.?( \w+){0,2} "
        r"garant(e|em|ira|irao)\b",
        rf"\bgarant(?!ido\b|ida\b)\w+( \w+){{0,3}} {_OUTCOME}",
        rf"\bgarantid[oa]s?( \w+){{0,3}} {_OUTCOME}",
        rf"\b{_OUTCOME}( \w+){{0,2}} garantid[oa]s?\b",
        r"\b(e|esta|fica) garantid[oa]\b",
        r"(^|[.!?] )garantid[oa]\b",
        r"\b(dou|damos|oferecemos|temos) (a |minha |nossa )?garantia\b",
        r"\bgarantia (total|de que)\b",
        r"\bcausa (e |esta )?ganha\b",
        # Aimed at the client: "te garante", "garante a voce", "seu direito esta garantido".
        r"\b(te|lhe) garant(?!ias?\b)\w*",
        r"\bgarant(o|e|em|imos|ira|irao) (a |para |pra )?(voce|voces|vc)\b",
        r"\bgarant(o|e|em|imos|ira|irao) (o |a |os |as )?(seu|sua|seus|suas)\b",
        r"\b(seu|sua|seus|suas)( \w+){1,3} garantid[oa]s?\b",
        r"\bgarantid[oa]s? (a|para|pra) (voce|voces|vc)\b",
        r"\bchances? de\b",
        r"\b(vai|vamos|ira) ganhar\b",
    ),
    "opinion": (r"\be valid[ao]\b", r"\bparece\b", r"\btem direito\b", r"\bvoce ganha\b"),
}
_CPF_FORMATTED = re.compile(
    r"(?<!\d)\d{3}\.\d{3}\.\d{3}[-\s]?\d{2}(?!\d)|(?<!\d)\d{9}-\d{2}(?!\d)"
)
_ELEVEN_DIGITS = re.compile(r"(?<!\d)\d{11}(?!\d)")
# URLs and bare domains; the lookbehind skips the domain part of e-mail addresses.
_LINK = re.compile(
    r"(?:https?://|www\.)\S+|(?<![@\w.-])(?:[a-z0-9-]+\.)+(?:com|net|org|br)\b(?:/\S*)?",
    re.IGNORECASE,
)


def fold(text: str) -> str:
    """Lowercase and strip accents."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _is_valid_cpf(digits: str) -> bool:
    # Check digits tell a bare CPF apart from an 11-digit phone number.
    if len(set(digits)) == 1:
        return False
    for size in (9, 10):
        total = sum(int(d) * (size + 1 - i) for i, d in enumerate(digits[:size]))
        if (total * 10) % 11 % 10 != int(digits[size]):
            return False
    return True


def extract_links(text: str) -> list[str]:
    return [link.rstrip(".,;:!?)\"'").lower() for link in _LINK.findall(text)]


def check_output(
    text: str,
    *,
    from_model: bool = False,
    sources: Collection[str] = (),
    retrieved_ids: Collection[str] = (),
    allowed_links: Collection[str] = (),
) -> list[str]:
    """Return the names of the violated rules; an empty list means the text may go out."""
    folded = fold(text)
    found = [
        name
        for name, patterns in _FORBIDDEN.items()
        if any(re.search(pattern, folded) for pattern in patterns)
    ]
    if _CPF_FORMATTED.search(text) or any(
        _is_valid_cpf(m) for m in _ELEVEN_DIGITS.findall(text)
    ):
        found.append("cpf")
    allowed = {link.lower() for link in allowed_links}
    if any(link not in allowed for link in extract_links(text)):
        found.append("link")
    if from_model:
        if not sources:
            found.append("missing_source")
        elif not set(sources) <= set(retrieved_ids):
            found.append("unknown_source")
    return found

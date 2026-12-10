"""Removal of CPF, RG and card numbers. Runs before anything else reads the text.

Phone numbers and dates are kept on purpose: the phone is collected in step 2.4.
"""

import re

REMOVED = "[dado removido]"

# CPF written with its usual punctuation: removed even with wrong check digits.
CPF_FORMATTED = re.compile(
    r"(?<!\d)\d{3}\.\d{3}\.\d{3}[-\s]?\d{2}(?!\d)|(?<!\d)\d{9}-\d{2}(?!\d)"
)
_ELEVEN_DIGITS = re.compile(r"(?<!\d)\d{11}(?!\d)")
# Between a keyword and its number only connector words are allowed, so that
# "nao vou passar o cpf, meu telefone e 81 98765-4321" keeps the phone.
_GAP = (
    r"(?:\s*(?::|-|\b(?:e|é|eh|n[º°o]|numero|número|do|de|credito|crédito|debito|débito)\b\.?))*"
    r"\s*"
)
# After the word "cpf", any 11 digits go, whatever the check digits and separators.
_CPF_KEYWORD = re.compile(rf"(\bcpf{_GAP})\d(?:[.\- ]?\d){{10}}(?!\d)", re.IGNORECASE)
# RG has no national format: the word "rg" (or "identidade") before it, or the
# dotted shape 12.345.678-9. Bare 7-9 digit numbers are left alone (local phones).
# After the keyword, spaces are only accepted in the grouped shape "12 345 678 9",
# so a phone written after an RG is not taken with it.
_RG_KEYWORD = re.compile(
    rf"(\b(?:rg|identidade){_GAP})"
    r"(?:\d{1,2} \d{3} \d{3}(?:[ -]?[\dx])?|\d(?:[.\-]?\d){4,11}(?:-?[\dx])?)(?![\d])",
    re.IGNORECASE,
)
_RG_FORMATTED = re.compile(r"(?<![\d.])\d{1,2}\.\d{3}\.\d{3}-[\dxX](?![\d])")
# Card: 4 groups of 4 or 4-6-5 (Amex) with separators, a 15-19 digit run that
# passes Luhn, or any 13-19 digits after the word "cartao".
_CARD_GROUPED = re.compile(
    r"(?<!\d)\d{4}([ .-])(?:\d{4}\1\d{4}\1\d{4}|\d{6}\1\d{5})(?!\d)"
)
_CARD_RUN = re.compile(r"(?<!\d)\d{15,19}(?!\d)")
_CARD_KEYWORD = re.compile(
    rf"(\bcart[aã]o{_GAP})\d(?:[ .\-]?\d){{12,18}}(?!\d)", re.IGNORECASE
)


def is_valid_cpf(digits: str) -> bool:
    """Check digits; they tell a bare CPF apart from most 11-digit phone numbers."""
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    for size in (9, 10):
        total = sum(int(d) * (size + 1 - i) for i, d in enumerate(digits[:size]))
        if (total * 10) % 11 % 10 != int(digits[size]):
            return False
    return True


def _passes_luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def remove_pii(text: str) -> str:
    """Replace CPF, RG and card numbers with "[dado removido]"."""
    keep_prefix = rf"\1{REMOVED}"
    text = _CPF_KEYWORD.sub(keep_prefix, text)
    text = _CARD_KEYWORD.sub(keep_prefix, text)
    text = _RG_KEYWORD.sub(keep_prefix, text)
    text = CPF_FORMATTED.sub(REMOVED, text)
    text = _RG_FORMATTED.sub(REMOVED, text)
    text = _CARD_GROUPED.sub(REMOVED, text)
    text = _CARD_RUN.sub(lambda m: REMOVED if _passes_luhn(m[0]) else m[0], text)
    return _ELEVEN_DIGITS.sub(lambda m: REMOVED if is_valid_cpf(m[0]) else m[0], text)

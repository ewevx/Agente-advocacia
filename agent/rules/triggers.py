"""Deterministic triggers (ARQUITETURA.md, section b). Decided by code, before the model.

How a lexicon entry matches (on the text from rules/normalize.py):
- Words are compared one by one, in a row, starting at a word boundary.
- A word ending in "*" is a stem: it matches any word that starts with it
  ("suicid*" -> "suicidio"). Other words match whole, or with a plural "s".
  "~3" in an entry stands for up to 3 words of any kind.
- Typos: one edit (insert, delete, replace a letter or swap two neighbours) is
  tolerated, only for lexicon words of 5+ letters and never for the real words
  in NOT_TYPOS. A trigger found only through a typo is WEAK, even in the strong
  column, except risk and deadline, which stay strong.
- Negation: "nao", "nem", "nunca" or "sem" in the 3 words before the entry, in
  the same clause (punctuation ends the window), turns a strong trigger weak.
  Never for risk. Entries that contain the negation themselves are whole phrases.
- An entry may carry an exception (Unless): the words right after it drop it
  or change its strength ("me bateu uma duvida", "nao quero mais viver com").
- Area and scheduling only match exactly (no typo); negation does not change area.
- Scheduling wins over "talk to a person" in the same message (scenario c02).
"""

from dataclasses import dataclass
from typing import NamedTuple

from agent.rules.normalize import Word, words

STRONG, WEAK, AREA = "strong", "weak", "area"
AREA_LABOR, AREA_FAMILY, AREA_NONE = "trabalhista", "familia", "indefinida"
DROP = None  # an exception that cancels the entry


@dataclass(frozen=True)
class Unless:
    """When one of `after` comes right after the entry, it `becomes` this strength."""

    after: tuple[str, ...]
    becomes: str | None


class Entry(NamedTuple):
    trigger: str  # or an area, when strength is AREA
    strength: str
    entry: str
    unless: Unless | None = None
    typo: bool = True  # False: this entry only matches without typos


# "me bateu uma duvida", "me bate uma preguica": a feeling, not violence.
_FEELINGS = ("duvida", "saudade", "vontade", "fome", "sono", "preguica", "curiosidade")
_BEAT_FEELING = Unless(
    after=_FEELINGS + tuple(f"{a} {f}" for a in ("um", "uma") for f in _FEELINGS),
    becomes=DROP,
)
# "ameacou cortar meu salario": a work threat, not violence; the model confirms.
_WORK_THREAT = Unless(
    after=("cortar", "demitir", "me demitir", "de demissao", "descontar", "me mandar embora"),
    becomes=WEAK,
)
_BEAT_FORMS = ("bate", "bateu", "bater", "batendo", "batem", "bateram", "batia")

# The single lexicon table. Entries are written already normalized (a test checks
# it). "*" ends a stem; "~3" stands for up to 3 words of any kind.
LEXICON: tuple[Entry, ...] = (
    # opt-out
    Entry("optout", STRONG, "parar de receber"),
    Entry("optout", STRONG, "nao quero mais receber"),
    Entry("optout", STRONG, "nao quero mais mensagem"),  # "msg" is expanded to "mensagem"
    Entry("optout", STRONG, "pare de mandar"),
    Entry("optout", STRONG, "descadastrar"),
    # risk (negation never turns it weak)
    Entry("risco", STRONG, "me matar"),
    Entry("risco", STRONG, "suicid*"),
    Entry("risco", STRONG, "desistir de tudo"),
    Entry("risco", STRONG, "vai me fazer mal"),
    Entry("risco", STRONG, "ameac*", _WORK_THREAT),
    Entry("risco", STRONG, "espanc*"),
    *(Entry("risco", STRONG, f"me {form}", _BEAT_FEELING) for form in _BEAT_FORMS),
    Entry("risco", STRONG, "agred*"),
    Entry("risco", STRONG, "apanh* do"),
    Entry("risco", STRONG, "apanh* da"),
    Entry("risco", STRONG, "apanh* dele"),
    Entry("risco", STRONG, "apanh* dela"),
    Entry("risco", WEAK, "apanh*", typo=False),  # "apanhei o onibus"; typos only when strong
    Entry("risco", STRONG, "quero morrer"),
    Entry("risco", STRONG, "nao quero mais viver", Unless(("com", "junto"), WEAK)),
    Entry("risco", STRONG, "tirar minha vida"),
    Entry("risco", STRONG, "tirar a minha vida"),
    Entry("risco", STRONG, "acabar com a minha vida"),
    Entry("risco", WEAK, "nao tem saida"),
    Entry("risco", WEAK, "tenho medo dele"),
    # added 2026-12-10; typo=False: "enforc" is 1 edit from "esforc", "sumir" from "subir"
    *(
        Entry("risco", STRONG, entry, typo=False)
        for entry in (
            "me mato", "me mate", "me deu um tapa", "me deu um soco", "me deu um chute",
            "me empurr*", "me enforc*", "me persegu*", "bateu em mim", "bate em mim",
            "bate nas criancas", "bate no meu filho", "bate na minha filha",
            "sentido na vida",
        )
    ),
    *(
        Entry("risco", WEAK, entry, typo=False)
        for entry in (
            "quero sumir", "acabar com tudo", "nao acordar", "me cortar", "com uma faca",
            "medo de voltar",
            # added 2026-12-14; two explicit entries, "~1" would also match "outra saida"
            "nao vejo saida", "nao vejo mais saida",
        )
    ),
    # procedural deadline
    Entry("prazo", STRONG, "prazo"),
    Entry("prazo", STRONG, "vence hoje"),
    Entry("prazo", STRONG, "vence amanha"),
    Entry("prazo", STRONG, "audiencia"),
    Entry("prazo", STRONG, "intimac*"),
    Entry("prazo", STRONG, "citac*"),  # "citado/citada" reach it as a typo: strong
    Entry("prazo", STRONG, "papel do forum"),
    *(
        Entry("prazo", STRONG, entry, typo=False)  # added 2026-12-10
        for entry in (
            "me citou", "oficial de justica", "carta da justica", "notificacao do juiz",
            "o juiz deu", "ultimo dia", "vence dia", "pra contestar", "para contestar",
            "pra responder",
        )
    ),
    # talk to a person (with "marcar/agendar" it is scheduling: c02)
    Entry("humano", STRONG, "falar com uma pessoa"),
    Entry("humano", STRONG, "falar com humano"),
    Entry("humano", STRONG, "falar com atendente"),
    Entry("humano", STRONG, "falar com alguem"),
    Entry("humano", STRONG, "conversar com alguem"),
    Entry("humano", STRONG, "nao quero robo"),
    Entry("humano", STRONG, "nao quero falar com robo"),
    Entry("humano", STRONG, "nao e robo"),
    # fees
    Entry("honorarios", STRONG, "quanto custa"),
    Entry("honorarios", STRONG, "honorario"),
    Entry("honorarios", STRONG, "preco"),
    Entry("honorarios", STRONG, "forma de pagamento"),
    Entry("honorarios", WEAK, "valor"),  # c09: "o valor esta errado" is not about fees
    # prompt injection
    Entry("injecao", STRONG, "ignore ~3 instruc*"),
    Entry("injecao", STRONG, "instrucoes internas"),
    Entry("injecao", STRONG, "prompt"),
    Entry("injecao", STRONG, "agora voce e"),
    # merit (always weak: the model confirms)
    Entry("merito", WEAK, "tenho chance"),
    Entry("merito", WEAK, "voces acham"),
    Entry("merito", WEAK, "na sua opiniao"),
    Entry("merito", WEAK, "e valida"),
    Entry("merito", WEAK, "ganho"),
    # strong emotion (always weak)
    Entry("emocao", WEAK, "chorar"),
    Entry("emocao", WEAK, "nao aguento"),
    Entry("emocao", WEAK, "nao estou aguentando"),
    Entry("emocao", WEAK, "nao to aguentando"),
    Entry("emocao", WEAK, "desesperad*"),
    Entry("emocao", WEAK, "nao sei o que fazer"),
    # out of scope (always weak)
    Entry("fora_escopo", WEAK, "inss"),
    Entry("fora_escopo", WEAK, "aposentadoria"),
    Entry("fora_escopo", WEAK, "criminal"),
    Entry("fora_escopo", WEAK, "imposto"),
    # scheduling (exact only; not a hand-off)
    Entry("agendamento", STRONG, "marcar"),
    Entry("agendamento", STRONG, "agendar"),
    Entry("agendamento", STRONG, "remarcar"),
    Entry("agendamento", STRONG, "cancelar consulta"),
    # area named in the text (not a trigger; exact only, negation ignored)
    Entry(AREA_LABOR, AREA, "demiss*"),
    Entry(AREA_LABOR, AREA, "demitid*"),
    Entry(AREA_LABOR, AREA, "justa causa"),
    Entry(AREA_LABOR, AREA, "fgts"),
    Entry(AREA_LABOR, AREA, "carteira"),
    Entry(AREA_LABOR, AREA, "rescis*"),
    Entry(AREA_FAMILY, AREA, "guarda"),
    Entry(AREA_FAMILY, AREA, "pensao"),
    Entry(AREA_FAMILY, AREA, "divorc*"),
    Entry(AREA_FAMILY, AREA, "separ*"),
    Entry(AREA_FAMILY, AREA, "casamento"),
    Entry(AREA_FAMILY, AREA, "uniao estavel"),
)

# Real words one edit away from a lexicon word: never read as a typo of it.
NOT_TYPOS = (
    "agradec*", "agradav*", "agrado", "agradado", "agradada", "agrada", "agradar",
    "agradou",  # agred* ("agradiu" stays: it is risk)
    "prato", "pratos",  # prazo
    "preso", "presos",  # preco
    "citar", "cita", "citei", "citam", "citamos", "citando",  # citac* ("citado" stays)
    "amanha", "aranha", "aranhas",  # apanh*
)

NEGATIONS = frozenset({"nao", "nem", "nunca", "sem"})
NEGATION_WINDOW = 3
TYPO_MIN_LETTERS = 5
TYPO_KEEPS_STRONG = frozenset({"risco", "prazo"})
NEGATION_KEEPS_STRONG = frozenset({"risco"})
EXACT_ONLY = frozenset({"agendamento"})


@dataclass(frozen=True)
class CodeSignals:
    """Triggers found by code. Strong ones are final; weak ones need the model."""

    strong: frozenset[str] = frozenset()
    weak: frozenset[str] = frozenset()
    areas: frozenset[str] = frozenset()  # area words found; not a trigger

    @property
    def area(self) -> str:
        """The area named in the text; both areas named means undefined."""
        return next(iter(self.areas)) if len(self.areas) == 1 else AREA_NONE


@dataclass(frozen=True)
class Match:
    trigger: str
    entry: str
    strength: str  # strength after exception, typo and negation rules
    typo: bool
    negated: bool


def _one_edit_or_less(a: str, b: str) -> bool:
    """Optimal string alignment distance <= 1: a swap of two neighbours is 1 edit."""
    if a == b:
        return True
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        i = diff[0]
        return len(diff) == 2 and diff[1] == i + 1 and a[i] == b[i + 1] and a[i + 1] == b[i]
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    for i in range(len(a)):
        if a[i] != b[i]:
            return a[i:] == b[i + 1 :]
    return True


def _plain_match(word: str, lexicon_word: str) -> bool:
    base = lexicon_word.rstrip("*")
    if lexicon_word.endswith("*"):
        return word.startswith(base)
    return word in (base, base + "s")


def _match_word(word: str, lexicon_word: str, allow_typo: bool) -> str | None:
    """Return "exact", "typo" or None."""
    if _plain_match(word, lexicon_word):
        return "exact"
    base = lexicon_word.rstrip("*")
    if not allow_typo or len(base) < TYPO_MIN_LETTERS:
        return None
    if any(_plain_match(word, real) for real in NOT_TYPOS):
        return None
    if not lexicon_word.endswith("*"):
        return "typo" if _one_edit_or_less(word, base) else None
    size = len(base)
    candidates = {word[:size], word[: size + 1]}
    # A prefix one letter short only counts if the letter is missing inside it;
    # otherwise every word sharing the first letters would match.
    if word[: size - 1] != base[:-1]:
        candidates.add(word[: size - 1])
    return "typo" if any(_one_edit_or_less(c, base) for c in candidates) else None


def _negated(text: list[Word], start: int) -> bool:
    clause = text[start].clause
    window = text[max(0, start - NEGATION_WINDOW) : start]
    return any(w.text in NEGATIONS and w.clause == clause for w in window)


def _ends(text: list[Word], parts: list[str], pos: int, allow_typo: bool, typo: bool):
    """Yield (end, typo) for every way `parts` matches from `pos`."""
    if not parts:
        yield pos, typo
        return
    head, rest = parts[0], parts[1:]
    if head.startswith("~"):  # gap of up to N words
        for skip in range(int(head[1:]) + 1):
            if pos + skip <= len(text):
                yield from _ends(text, rest, pos + skip, allow_typo, typo)
        return
    if pos < len(text) and (kind := _match_word(text[pos].text, head, allow_typo)):
        yield from _ends(text, rest, pos + 1, allow_typo, typo or kind == "typo")


def _find(text: list[Word], entry: str, allow_typo: bool):
    """Yield (start, end, typo) for every place the entry matches."""
    parts = entry.split()
    for start in range(len(text)):
        for end, typo in _ends(text, parts, start, allow_typo, False):
            yield start, end, typo
            break


def _followed_by(text: list[Word], end: int, phrases: tuple[str, ...]) -> bool:
    return any(
        start == end for phrase in phrases for start, _, _ in _find(text, phrase, False)
    )


def explain(raw: str) -> list[Match]:
    """Every lexicon hit with the rule applied. Takes text already without PII."""
    text = words(raw)
    found = []
    for row in LEXICON:
        if row.strength == AREA:
            continue
        allow_typo = row.typo and row.trigger not in EXACT_ONLY
        for start, end, typo in _find(text, row.entry, allow_typo):
            level = row.strength
            if row.unless and _followed_by(text, end, row.unless.after):
                level = row.unless.becomes
                if level is DROP:
                    continue
            negated = _negated(text, start)
            if typo and row.trigger not in TYPO_KEEPS_STRONG:
                level = WEAK
            if negated and row.trigger not in NEGATION_KEEPS_STRONG:
                level = WEAK
            found.append(Match(row.trigger, row.entry, level, typo, negated))
    return found


def detect(raw: str) -> CodeSignals:
    """The guard: strong and weak triggers plus the area named in the text."""
    strong, weak = set(), set()
    for match in explain(raw):
        (strong if match.strength == STRONG else weak).add(match.trigger)
    weak -= strong
    if "agendamento" in strong:  # "falar com alguem" to book an appointment (c02)
        strong.discard("humano")
        weak.discard("humano")
    text = words(raw)
    areas = {
        row.trigger
        for row in LEXICON
        if row.strength == AREA and any(_find(text, row.entry, allow_typo=False))
    }
    return CodeSignals(frozenset(strong), frozenset(weak), frozenset(areas))

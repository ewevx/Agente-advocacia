"""Simulated scheduling: book, reschedule and cancel by code (step 2.5).

The dialog lives in `state["agendamento"]`:
    acao      marcar, remarcar or cancelar
    etapa     data -> escolher -> nome -> contato        (marcar)
              data -> escolher                            (remarcar)
              confirmar_cancelamento                      (cancelar)
    propostos slots offered, as stored text
    escolhido the slot the client chose
    falhas    consecutive answers the code did not understand (2 = hand off)
    nome, retried, dados_feitos   contact collection (nodes/contato.py)
    turno     turn that last touched the dialog; `saida` drops it when another node
              answered (risk, opt-out, deadline, human, fees... interrupt it)

Everything is decided by code. The model only classified the message in the graph.
The dialog is lost on restart (in-memory checkpointer); a confirmed booking is in the
Repositorio and is not.
"""

import re
from datetime import datetime, timedelta

from langgraph.runtime import Runtime

from agent import messages
from agent.data.repository import Agendamento
from agent.nodes.contato import (
    GAVE_UP,
    OK,
    ContactInfo,
    can_ask_contact,
    capture_contact,
    capture_name,
    register_contact,
)
from agent.nodes.transbordo import raise_priority
from agent.rules.hours import to_recife, within_hours
from agent.rules.normalize import fold
from agent.rules.slots import (
    MAX_DAYS_AHEAD,
    Request,
    describe,
    free_slots,
    from_text,
    lawyer_for,
    parse_request,
    to_text,
)
from agent.state import STATUS_HANDED_OFF, AgentState, TurnContext

_NO = re.compile(r"\b(nao|nunca|nenhum|nenhuma|outro|outra|deixa|esquece|desisti)\b")
_YES = re.compile(r"\b(sim|ok|certo|claro|confirmo|confirmar|isso|pode|combinado|beleza)\b")
_ORDINAL = re.compile(r"\b(primeir[oa]|segundo|terceir[oa]|ultim[oa])\b|\bsegunda opcao\b")
_NUMBER = re.compile(r"(?:(?:a|o|opcao|numero|horario)\s+)*(\d)[.)!]*")
_REMARK = re.compile(r"\bremarc")
_CANCEL = re.compile(r"\b(cancel|desmarc)")


def _reply(state: AgentState, text: str, dialog: dict | None = None) -> dict:
    if dialog is not None:
        dialog = {**dialog, "turno": state["turno"]}
    return {"resposta": text, "agendamento": dialog, "do_modelo": False}


def _handoff(state: AgentState) -> dict:
    """Scheduling not concluded: normal priority, to the team (docs/roteamento.md)."""
    return {
        "resposta": messages.SCHEDULING,
        "status": STATUS_HANDED_OFF,
        "prioridade": raise_priority(state.get("prioridade"), "normal"),
        "agendamento": None,
        "do_modelo": False,
    }


def _unclear(state: AgentState, dialog: dict, text: str) -> dict:
    """First time: ask again. Second time in a row: hand off."""
    if dialog.get("falhas", 0) >= 1:
        return _handoff(state)
    return _reply(state, text, {**dialog, "falhas": dialog.get("falhas", 0) + 1})


def _action(state: AgentState, text: str) -> str:
    folded = fold(text)
    if _REMARK.search(folded):
        return "remarcar"
    if _CANCEL.search(folded):
        return "cancelar"
    intent = (state.get("classificacao") or {}).get("intencao")
    return {"remarcar": "remarcar", "cancelar": "cancelar"}.get(intent, "marcar")


def _now(ctx: TurnContext) -> datetime:
    return to_recife(ctx.deps.clock())


def _booked(ctx: TurnContext, lawyer: str, now: datetime) -> frozenset[str]:
    # One wide query: the search never goes past a year ahead.
    last = now.date() + timedelta(days=400)
    return ctx.deps.repo.horarios_ocupados(
        lawyer, f"{now:%Y-%m-%d}T00:00", f"{last:%Y-%m-%d}T23:59"
    )


def _slots(
    ctx: TurnContext, request: Request, lawyer: str, *, from_end: bool = False
) -> list[datetime]:
    now = _now(ctx)
    return free_slots(request, now, lawyer, _booked(ctx, lawyer, now), from_end=from_end)


def _propose(
    state: AgentState,
    ctx: TurnContext,
    dialog: dict,
    request: Request,
    lawyer: str,
    *,
    lead: str = "",
) -> dict:
    # A day beyond 30 days from today: say so and offer the farthest free slots.
    beyond = request.date is not None and request.date > (
        _now(ctx).date() + timedelta(days=MAX_DAYS_AHEAD)
    )
    slots = _slots(ctx, request, lawyer, from_end=beyond)
    if not slots:
        return _handoff(state)
    if beyond:
        lead = f"{lead}\n\n{messages.BOOKING_HORIZON}" if lead else messages.BOOKING_HORIZON
    options = "\n".join(f"{i}) {describe(s)}" for i, s in enumerate(slots, 1))
    if dialog["acao"] == "remarcar":
        old = ctx.deps.repo.ler_agendamento(state["conversa_id"])
        intro = f"Posso remarcar a sua consulta de {describe(from_text(old.inicio))}"
    else:
        intro = "Posso marcar a consulta inicial (45 minutos)"
    text = (
        f"{intro}, com {lawyer}. Horários livres:\n{options}\n"
        f"Responda com o número, ou diga outro dia ou período. {messages.AGENDA_SIMULATED}"
    )
    dialog = {**dialog, "etapa": "escolher", "propostos": [to_text(s) for s in slots], "falhas": 0}
    return _reply(state, f"{lead}\n\n{text}" if lead else text, dialog)


def _from_request(
    state: AgentState, ctx: TurnContext, dialog: dict, lawyer: str, *, first: bool, lead: str = ""
) -> dict:
    """Read the day and time the client wants and propose slots."""
    request = parse_request(ctx.text, _now(ctx).date())
    # Nothing named on the first message means "any time": offer the earliest slots.
    if request is None or (request.is_empty() and not first):
        return _unclear(state, {**dialog, "etapa": "data"}, messages.BOOKING_ASK_DATE)
    return _propose(state, ctx, dialog, request, lawyer, lead=lead)


def _start(state: AgentState, ctx: TurnContext) -> dict:
    action = _action(state, ctx.text)
    current = ctx.deps.repo.ler_agendamento(state["conversa_id"])
    dialog = {"acao": action, "etapa": "data", "falhas": 0}
    if action == "marcar" and current:
        when = describe(from_text(current.inicio))
        return _reply(
            state,
            f"Você já tem uma consulta confirmada: {when}, com {current.advogado}. "
            f"Se quiser, posso remarcar ou cancelar. {messages.AGENDA_SIMULATED}",
        )
    if action != "marcar" and not current:
        return _reply(state, messages.BOOKING_NONE, {"acao": "marcar", "etapa": "data", "falhas": 0})
    if action == "cancelar":
        when = describe(from_text(current.inicio))
        text = f"Você quer cancelar a consulta de {when}, com {current.advogado}? Responda sim ou não."
        return _reply(state, text, {**dialog, "etapa": "confirmar_cancelamento"})
    lawyer = current.advogado if current else lawyer_for(state.get("area", "indefinida"))
    # Outside opening hours (c12): say so, then offer the next business slots.
    lead = "" if within_hours(_now(ctx)) else messages.OUT_OF_HOURS
    return _from_request(state, ctx, dialog, lawyer, first=True, lead=lead)


def _read_choice(text: str, proposed: list[datetime]) -> datetime | None:
    """A slot named by number, ordinal, or by day and hour that fits exactly one."""
    folded = fold(text).strip()
    index = None
    if m := _NUMBER.fullmatch(folded):
        index = int(m[1]) - 1
    elif m := _ORDINAL.search(folded):
        word = m[0]
        index = {"p": 0, "s": 1, "t": 2, "u": len(proposed) - 1}[word[0]]
    return proposed[index] if index is not None and 0 <= index < len(proposed) else None


def _choose(state: AgentState, ctx: TurnContext, dialog: dict, lawyer: str) -> dict:
    proposed = [from_text(s) for s in dialog["propostos"]]
    folded = fold(ctx.text)
    chosen = _read_choice(ctx.text, proposed)
    if chosen is None:
        request = parse_request(ctx.text, _now(ctx).date())
        if request is None:
            return _unclear(state, dialog, messages.BOOKING_CHOOSE)
        if not request.is_empty():
            fits = [s for s in proposed if request.matches(s)]
            if len(fits) == 1 and not _NO.search(folded):
                chosen = fits[0]
            else:  # a new preference: offer again
                return _propose(state, ctx, dialog, request, lawyer)
        elif _NO.search(folded):
            return _reply(state, messages.BOOKING_OTHER, {**dialog, "etapa": "data", "falhas": 0})
        elif _YES.search(folded) and len(proposed) == 1:
            chosen = proposed[0]
        else:
            return _unclear(state, dialog, messages.BOOKING_CHOOSE)
    if chosen not in _slots(ctx, Request(date=chosen.date(), hour=chosen.hour), lawyer):
        return _propose(
            state, ctx, dialog, Request(date=chosen.date()), lawyer, lead=messages.BOOKING_SLOT_TAKEN
        )
    dialog = {**dialog, "escolhido": to_text(chosen), "falhas": 0}
    if dialog["acao"] == "remarcar" or dialog.get("dados_feitos") or ctx.deps.repo.ler_contato(
        state["conversa_id"]
    ):
        return _finalize(state, ctx, dialog, lawyer)
    return _ask_contact(
        state,
        f"Anotei {describe(chosen)}, com {lawyer}. {messages.BOOKING_ASK_NAME}",
        {**dialog, "etapa": "nome", "retried": False},
    )


def _ask_contact(state: AgentState, text: str, dialog: dict) -> dict:
    """Name and contact are asked only through can_ask_contact: with risk seen and the
    emergency numbers not shown yet, the numbers go first, in the same reply."""
    allowed = can_ask_contact(
        booking_confirmed=True,
        handed_off=state.get("status") == STATUS_HANDED_OFF,
        optout=bool(state.get("optout")),
        risk=bool(state.get("risco_visto")),
        numbers_shown=bool(state.get("numeros_mostrados")),
    )
    if not allowed:
        text = f"{messages.EMERGENCY_NUMBERS}\n\n{text}"
    return _reply(state, text, dialog)


def _finalize(
    state: AgentState, ctx: TurnContext, dialog: dict, lawyer: str, *, note: str = ""
) -> dict:
    """Write the booking (for a reschedule: cancel the old one in the same transaction)."""
    repo, cid = ctx.deps.repo, state["conversa_id"]
    old = repo.ler_agendamento(cid)
    area = old.area if old and dialog["acao"] == "remarcar" else state.get("area", "indefinida")
    booking = Agendamento(cid, area, lawyer, dialog["escolhido"])
    done = (
        repo.remarcar_agendamento(cid, booking)
        if dialog["acao"] == "remarcar"
        else repo.gravar_agendamento(booking)
    )
    if not done:
        if dialog["acao"] == "remarcar" and old is None:
            return _reply(state, messages.BOOKING_NONE, {"acao": "marcar", "etapa": "data", "falhas": 0})
        # Someone took the time first: offer other slots, the contact is already saved.
        again = {**dialog, "dados_feitos": True}
        day = Request(date=from_text(dialog["escolhido"]).date())
        return _propose(state, ctx, again, day, lawyer, lead=messages.BOOKING_SLOT_TAKEN)
    when = describe(from_text(booking.inicio))
    verb = "remarcada" if dialog["acao"] == "remarcar" else "confirmada"
    tail = " A consulta anterior foi cancelada." if dialog["acao"] == "remarcar" else ""
    text = (
        f"Consulta {verb}: {when}, com {lawyer}, duração de 45 minutos.{tail} "
        f"{messages.AGENDA_SIMULATED}"
    )
    return _reply(state, f"{note}\n\n{text}" if note else text)


def _collect(state: AgentState, ctx: TurnContext, dialog: dict, lawyer: str) -> dict:
    """Name, then ONE contact, with the 2.4 functions. Giving up never blocks the booking."""
    retried = bool(dialog.get("retried"))
    if dialog["etapa"] == "nome":
        result = capture_name(ctx.text, retried=retried)
        if result.outcome == OK:
            dialog = {**dialog, "etapa": "contato", "nome": result.value, "retried": False}
            return _ask_contact(state, messages.BOOKING_ASK_CONTACT, dialog)
    else:
        result = capture_contact(ctx.text, retried=retried)
        if result.outcome == OK:
            info: ContactInfo = result.value
            register_contact(ctx.deps.repo, state["conversa_id"], dialog["nome"], info)
            return _finalize(state, ctx, {**dialog, "nome": None, "dados_feitos": True}, lawyer,
                             note=messages.CONTACT_SAVED)
    if result.outcome == GAVE_UP:
        return _finalize(state, ctx, {**dialog, "nome": None, "dados_feitos": True}, lawyer,
                         note=result.reply)
    return _reply(state, result.reply, {**dialog, "retried": True})


def _continue(state: AgentState, ctx: TurnContext, dialog: dict) -> dict:
    folded = fold(ctx.text)
    etapa = dialog["etapa"]
    if etapa == "confirmar_cancelamento":
        if _NO.search(folded):
            return _reply(state, messages.BOOKING_KEPT)
        if _YES.search(folded):
            current = ctx.deps.repo.ler_agendamento(state["conversa_id"])
            if current is None or not ctx.deps.repo.cancelar_agendamento(state["conversa_id"]):
                return _reply(state, messages.BOOKING_NONE, {"acao": "marcar", "etapa": "data", "falhas": 0})
            when = describe(from_text(current.inicio))
            return _reply(
                state,
                f"Consulta cancelada ({when}). Se quiser marcar outro horário, é só dizer. "
                f"{messages.AGENDA_SIMULATED}",
            )
        return _unclear(state, dialog, messages.BOOKING_YES_NO)
    current = ctx.deps.repo.ler_agendamento(state["conversa_id"])
    lawyer = current.advogado if dialog["acao"] == "remarcar" and current else lawyer_for(
        state.get("area", "indefinida")
    )
    if etapa == "data":
        if _NO.search(folded):
            return _reply(state, messages.BOOKING_DROPPED)
        return _from_request(state, ctx, dialog, lawyer, first=False)
    if etapa == "escolher":
        return _choose(state, ctx, dialog, lawyer)
    return _collect(state, ctx, dialog, lawyer)


def agendar(state: AgentState, runtime: Runtime[TurnContext]) -> dict:
    ctx = runtime.context
    dialog = state.get("agendamento")
    if dialog and dialog.get("etapa"):
        return _continue(state, ctx, dialog)
    return _start(state, ctx)

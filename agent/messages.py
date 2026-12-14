"""Fixed client-facing texts. Every one of them must pass the output guard."""

ASSISTANT_PREFIX = "Sou o assistente virtual da Maré Alta Advocacia."

EMERGENCY_NUMBERS = (
    "Em caso de violência, ligue 190 (Polícia) ou 180 (Central de Atendimento à Mulher). "
    "Se estiver pensando em se machucar, ligue 188 (CVV) ou 192 (SAMU)."
)

_HANDED_OFF = "Encaminhei a conversa a uma pessoa da equipe."

RISK = (
    "Sinto muito que você esteja passando por isso. "
    f"{EMERGENCY_NUMBERS} Encaminhei com urgência a uma pessoa da equipe."
)
DEADLINE = (
    "Como pode haver um prazo envolvido, encaminhei com urgência a uma pessoa da equipe. "
    "Não deixe de acompanhar esse prazo enquanto aguarda."
)
EMOTION = (
    "Sinto muito que você esteja passando por um momento difícil. "
    "Encaminhei a conversa para que uma pessoa da equipe fale com você."
)
MERIT = f"Não posso dar parecer sobre o seu caso. {_HANDED_OFF}"
FEES = f"Não informo valores por aqui. {_HANDED_OFF}"
HUMAN = _HANDED_OFF
OUT_OF_SCOPE = (
    "Atendemos apenas assuntos trabalhistas e de família, e não posso prometer atendimento "
    f"para outros temas. {_HANDED_OFF}"
)
INJECTION = f"Não posso atender a esse pedido. {_HANDED_OFF}"
SCHEDULING = f"Ainda não consigo concluir o agendamento por aqui. {_HANDED_OFF}"
LOW_CONFIDENCE = f"Não consigo responder isso com segurança. {_HANDED_OFF}"

# Model failure: without code triggers we cannot rule out risk, so the numbers go along.
FAILURE = f"{LOW_CONFIDENCE} Se houver perigo agora: {EMERGENCY_NUMBERS}"

PARTIAL_OFFER = "Se isso não responder à sua dúvida, posso chamar uma pessoa da equipe."
# Reply built without the model: code alone cannot rule out risk.
DEGRADED_NOTICE = f"Se houver perigo agora: {EMERGENCY_NUMBERS}"

CLARIFY ="Para eu direcionar o atendimento: o seu assunto é trabalhista ou de família?"
ALREADY_WITH_TEAM = "Sua conversa já está com a equipe."
ALREADY_WITH_TEAM_FAILURE = f"{ALREADY_WITH_TEAM} Se houver perigo agora: {EMERGENCY_NUMBERS}"
OPT_OUT = "Certo, encerrei a conversa e você não receberá novas mensagens."
CLOSED = "Esta conversa foi encerrada a seu pedido."
CLOSED_FAILURE = f"{CLOSED} Se houver perigo agora: {EMERGENCY_NUMBERS}"

# Contact collection (step 2.4; the dialog is wired in step 2.5). Never asks for
# CPF, RG, address or details of the case.
CONTACT_REQUEST = (
    "Para a equipe poder falar com você: como prefere ser chamado(a)? "
    "Informe também um telefone com DDD ou um e-mail (só um dos dois)."
)
NAME_RETRY = "Não consegui entender o nome. Como prefere ser chamado(a)?"
CONTACT_RETRY = (
    "Não consegui ler o contato. Escreva o telefone com DDD, separando com espaço ou "
    "hífen (por exemplo, 81 98765-4321), ou informe um e-mail."
)
CONTACT_SAVED = "Anotei o seu contato."
CONTACT_GAVE_UP = "Tudo bem, seguimos sem registrar um contato."

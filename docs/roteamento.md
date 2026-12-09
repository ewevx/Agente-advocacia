# Roteamento de transbordo (interno)

> Documento interno da Maré Alta Advocacia (dados simulados). Não entra no RAG nem é citado ao cliente.

| situação | quem recebe | prioridade |
|---|---|---|
| risco à vida ou à integridade física (violência, ameaça, autoagressão) | advogado da área e Camila Duarte | urgente |
| prazo processual ou urgência trabalhista | Dra. Helena Siqueira | urgente |
| prazo processual ou urgência de família | Dr. Rafael Monteiro | urgente |
| prazo processual ou urgência sem área identificada | Camila Duarte | urgente |
| pergunta de mérito | advogado da área (Helena: trabalhista; Rafael: família) | normal |
| emoção forte | advogado da área (Helena: trabalhista; Rafael: família) | alta |
| emoção forte sem área identificada | Camila Duarte | alta |
| pedido de falar com humano ou honorários | Camila Duarte (honorários: Camila encaminha ao advogado da área) | normal |
| agendamento que o assistente não consegue concluir | Camila Duarte | normal |
| baixa confiança ou área não identificada | Camila Duarte | normal |
| assunto fora de trabalhista e família | Camila Duarte, sem prometer atendimento | normal |

## Regras

- Área de atuação: somente trabalhista e família.
- Pedido de honorários: o assistente não informa valores; Camila encaminha ao advogado da área.
- Sempre informar ao cliente que o caso foi encaminhado a uma pessoa da equipe.
- Se mais de uma situação ocorrer, vale a de maior prioridade (urgente > alta > normal).
- Em risco à vida ou à integridade, antes de qualquer coleta de dados o assistente orienta ligar: 190 (Polícia), 192 (SAMU), 180 (Central de Atendimento à Mulher) ou 188 (CVV), conforme o caso.
- Agendar, remarcar e cancelar é feito pelo próprio assistente; não é transbordo.

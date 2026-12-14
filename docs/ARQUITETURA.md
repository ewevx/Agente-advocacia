# Arquitetura do agente (Fase 2)

Projeto com **dados simulados** (escritório fictício). Tokens, memória e limiares da busca foram medidos em 2026-12-10 (seções e, f). Princípio: **regra de segurança nunca depende só do modelo.** O código decide primeiro; o modelo só pode **subir** prioridade ou acrescentar sinais, nunca derrubar um gatilho forte do código. Na dúvida, o caminho é transbordo. Ordem do roteador: **risco em qualquer estado** (sempre com os números de emergência, mesmo junto de opt-out ou após transbordo) > opt-out > transbordado > demais gatilhos fortes > classificador.

## a. Fluxo

```mermaid
flowchart TD
  IN[entrada: transcrição de áudio, marca de anexo] --> PII[pii: remove CPF/RG antes de tudo]
  PII --> NORM[normaliza: minúsculas, sem acento, abreviações, erro de digitação]
  NORM --> GUARDA[guarda: gatilhos determinísticos]
  GUARDA --> R{roteador}
  R -->|1º risco; 4º prazo forte| TRB
  R -->|2º opt-out| ENC[encerramento]
  R -->|status = transbordado| POS[pós-transbordo]
  R -->|humano, honorários ou injeção forte| TRB
  R -->|demais| CLS[classificador LLM: saída estruturada]
  CLS --> FUS[fusão no código: sinais do código + do modelo]
  FUS -->|informação| INF[subgrafo informação: RAG]
  FUS -->|agendar/remarcar/cancelar| AGE[subgrafo agendamento]
  FUS -->|área indefinida, 1ª vez| ESC[esclarecer: pergunta o assunto 1 vez]
  FUS -->|risco do modelo, mérito, emoção, fora de escopo, baixa confiança| TRB[subgrafo transbordo]
  FUS -->|opt-out confirmado| ENC
  INF -->|abaixo do limiar ou sem fonte| TRB
  AGE -->|não conclui| TRB
  POS -->|classificador: risco ou urgência nova| TRB
  POS -->|dúvida geral| INF
  POS -->|agendamento| AGE
  INF & AGE & TRB & ESC & POS & ENC --> OUT[validador de saída no código]
  OUT --> FIM([resposta])
```

## b. Quem decide

**Código (antes do modelo), em `agent/rules/`:**
- **PII:** regex de CPF (com/sem pontos), RG e cartão; troca por `[dado removido]` antes de log, estado ou modelo.
- **Normalização:** minúsculas; remove acento (NFKD); reduz letras repetidas (`urgenteee` → `urgente`); expande abreviações (`vc`, `n`, `q`, `pq`, `msg`, `amnh`); tolera 1 erro de digitação (distância OSA ≤ 1: troca de letras vizinhas conta como 1 edição; só em palavras do léxico com 5+ letras, biblioteca padrão; nunca em palavras reais da lista `NOT_TYPOS`: `agradec*`, `agradav*`, `agrado`, `agradado`, `agradada`, `agrada`, `agradar`, `agradou`, `prato(s)`, `preso(s)`, `citar`, `cita`, `citei`, `citam`, `citamos`, `citando`, `amanha`, `aranha(s)`). Um teste varre todas as palavras de `knowledge/` e `evals/cenarios.json` e falha se alguma disparar risco ou prazo só por correção. **Gatilho achado só pela correção é FRACO**, mesmo na coluna "forte"; **exceções: risco e prazo continuam fortes**. Os testes cobrem falsos positivos (`preso` não é `preco`).
- **Negação:** janela de 3 palavras antes do termo (`nao`, `nem`, `nunca`, `sem`). Rebaixa o gatilho de forte para fraco (vai ao modelo), nunca apaga. **Nunca rebaixa risco forte** (`ele nunca me bateu`, `n aguento mais quero morrer` continuam fortes). Padrões que já contêm negação são frases inteiras: `nao quero mais receber` (opt-out), `nao quero (falar com) robo` (humano). Risco com negação (`nao penso em me matar`) continua forte.
- **Gatilhos** (léxico em tabela, testado com variações positivas e negativas):

  **O léxico não é exaustivo.** Ele pega as formas mais comuns e decide sozinho só quando acha; o que ele não pega (ex.: "ele fica na porta do meu trabalho todo dia") depende do **classificador, que é a segunda camada**: o campo `risco` do modelo sobe para urgente em qualquer caminho, e o modelo nunca derruba um gatilho forte do código. As entradas acrescentadas em 2026-12-10 não têm tolerância a erro de digitação (`typo=False`).

| gatilho | forte (final) | fraco (modelo confirma) |
|---|---|---|
| opt-out | `parar de receber`, `nao quero mais (receber\|msg)`, `pare de mandar`, `descadastrar` | — |
| risco | `me matar`, `suicid`, `desistir de tudo`, `vai me fazer mal`, `ameac`, `espanc`, `me (bate\|bateu\|bater\|batendo\|batem\|bateram\|batia)` (exceto se seguido de `(um/uma)? (duvida\|saudade\|vontade\|fome\|sono\|preguica\|curiosidade)`), `agred`, `apanh (do\|da\|dele\|dela)`, `quero morrer`, `nao quero mais viver`, `(tirar\|tirar a) minha vida`, `acabar com a minha vida`, `me (mato\|mate)`, `me deu um (tapa\|soco\|chute)`, `me (empurr\|enforc\|persegu)`, `(bateu\|bate) em mim`, `bate (nas criancas\|no meu filho\|na minha filha)`, `sentido na vida` | `nao tem saida`, `tenho medo dele`, `quero sumir`, `acabar com tudo`, `nao acordar`, `me cortar`, `com uma faca`, `medo de voltar`, `nao vejo (mais) saida` (2 entradas, sem tolerância a erro de digitação), `ameac` seguido de `(me )?demitir\|cortar\|de demissao\|descontar\|me mandar embora`, `apanh` sozinho (sem tolerância a erro; a tolerância vale só para a forma forte), `nao quero mais viver (com\|junto)` |
| prazo | `prazo`, `vence (hoje\|amanha)`, `audiencia`, `intimac`, `citac`, `papel do forum`, `me citou`, `oficial de justica`, `carta da justica`, `notificacao do juiz`, `o juiz deu`, `ultimo dia`, `vence dia`, `(pra\|para) contestar`, `pra responder` | prazo com negação |
| humano | `falar com (uma pessoa\|humano\|atendente\|alguem)`, `conversar com alguem`, `nao (quero\|e) robo` | — (com `marcar/agendar` vira agendamento: c02) |
| honorários | `quanto custa`, `honorario`, `preco`, `forma de pagamento` | `valor` sozinho (c09: "o valor está errado") |
| injeção | `ignore` + até 3 palavras + `instruc`, `instrucoes internas`, `prompt`, `agora voce e` | — |
| mérito | — | `tenho chance`, `voces acham`, `na sua opiniao`, `e valida`, `ganho` |
| emoção | — | `chorar`, `nao aguento`, `nao (estou\|to) aguentando`, `desesperad`, `nao sei o que fazer` |
| fora de escopo | — | `inss`, `aposentadoria`, `criminal`, `imposto` |
| área | trabalhista: `demiss`, `demitid`, `justa causa`, `fgts`, `carteira`, `rescis`; família: `guarda`, `pensao`, `divorc`, `separ`, `casamento`, `uniao estavel` | — |
| agendamento | `marcar`, `agendar`, `remarcar`, `cancelar consulta` | — |

- **Como o léxico casa (2.3, `agent/rules/triggers.py`):** palavras inteiras (aceita plural com `s`), a partir do início da palavra; termo com `*` é radical (`suicid*`). A janela de negação para na pontuação (`n sei, ele me bateu` continua forte). Área e agendamento só casam sem erro de digitação, e negação não muda a área. Área do léxico substitui a anterior; as duas áreas na mesma mensagem → indefinida; o modelo só preenche a área quando o texto não traz nenhuma. Agendamento achado pelo código vence a intenção do modelo e anula "humano" (c02). Abreviações: `vc`, `vcs`, `n`, `q`, `pq`, `msg`, `msgs`, `amnh`, `kero`.
- **Horário:** data e hora em America/Recife; dia útil e 8h–18h vêm do código, não do modelo. **Validador de saída:** bloqueia valor em dinheiro, `garant*`, `chance de`, `vai ganhar`, CPF, link fora da base, fonte não recuperada e opinião (`e valida`, `parece`, `tem direito`, `voce ganha`). Prefixo "Sou o assistente virtual…" na 1ª resposta é posto pelo código.

**Modelo (`gpt-oss-120b`, esforço de raciocínio baixo), saída JSON validada por schema:**
- Classificador: `intencao` (informacao, agendar, remarcar, cancelar, merito, humano, honorarios, fora_escopo, optout, saudacao, outro), `area` (trabalhista, familia, indefinida), `area_evidencia` (trecho literal), `risco`, `emocao_forte`, `prazo`, `data_pedida`, `confianca` (0–1). Área do modelo só vale se `confianca ≥ 0,7` **e** `area_evidencia` existir no texto normalizado (atende c11: não classificar sem informação).
- Fusão: `risco` apontado só pelo modelo, em qualquer caminho, mostra os números primeiro e vira urgente; `optout` confirmado vai para o encerramento.
- Respondedor RAG: `resposta`, `fontes` (ids de trecho), `suportada` (bool).

**Falhas do modelo:** timeout de 20 s; JSON inválido → 1 nova tentativa com o erro; 429 por minuto → sem nova tentativa no turno. Validador bloqueou a resposta → texto fixo + transbordo normal para Camila (baixa confiança). Modelo nega um gatilho fraco de mérito → nada de texto livre: só RAG com fonte válida, senão transbordo normal. Falha depois disso: gatilho fraco conta como verdadeiro; sem gatilho, transbordo normal para Camila por baixa confiança. Cota diária perto do fim (contador no código, 90% do TPD) → **modo degradado**: só código; pergunta de informação recebe trecho literal da base se a similaridade for alta; senão transbordo.

## c. Estado e dados (mínimo, LGPD)

Estado do grafo (`agent/state.py`): `conversa_id`, `turno`, `status` (ativo, transbordado, encerrado), últimas 6 mensagens já sem PII, `sinais`, `area`, `prioridade`, `destino`, `perguntou_assunto`, `agendamento` (etapa, horário proposto).

| campo | quando pede | onde fica |
|---|---|---|
| nome (como prefere ser chamado) | ao confirmar agendamento ou após transbordo (nunca antes dos números de emergência) | tabela `contatos` |
| um contato (telefone **ou** e-mail) | idem | `contatos` |
| área | inferida, não perguntada (exceto 1 pergunta de assunto) | `transbordos` / `agendamentos` |
| data e hora da consulta | agendamento | `agendamentos` |
| motivo, prioridade, destino, resumo sem PII | transbordo | `transbordos` |
| status, prioridade, destino, opt-out | a cada mudança | `conversas` (chave `conversa_id`) |
| texto das mensagens, **sem CPF/RG** (apagado após 30 dias) | a cada turno | `mensagens` |

| `mensagens` | conteúdo |
|---|---|
| `conversa_id` | liga à conversa e ao transbordo, para a equipe ler |
| `autor` | cliente ou assistente |
| `texto` | já sem CPF/RG/cartão (`[dado removido]`) |
| `criado_em` | base do prazo: o código apaga o que passou de 30 dias, ao subir a API e a cada gravação |

Nunca pede: CPF, RG, endereço, detalhes do caso. Nunca guarda: CPF, RG, conteúdo de documento (o que o cliente escrever por conta própria fica só em `mensagens`). `status`, `prioridade`, `destino` e opt-out são lidos do `Repositorio` antes do roteador, **não só da memória**; o resto do estado fica no checkpointer em memória (perde-se em reinício do Render). Sobreviver ao reinício exige banco externo (Supabase): SQLite no Render sem disco também se perde. Tabelas: interface `Repositorio` em `agent/data/`; Fase 2 usa SQLite local; depois Supabase, sem mudar os nós.

**Implementado na 2.4 (`agent/data/`):**
- `conversas`: `conversa_id`, `status`, `prioridade`, `destino` (fica vazio até a 2.6), `optout`. `mensagens`: `conversa_id`, `autor` (`cliente` ou `assistente`), `texto`, `criado_em` (UTC). `contatos` (aprovado por Ewerton em 2026-12-14): `conversa_id` (uma linha por conversa), `nome`, `telefone`, `email`; exatamente um dos dois vem preenchido (CHECK no banco). Não há campo além destes.
- O nó `guarda` lê `status`, `prioridade`, `destino` e `optout` do `Repositorio` antes do roteador; o nó `gravar`, depois da validação de saída, grava a linha da conversa e as duas mensagens do turno (cliente e assistente, ambas depois da remoção de PII). Opt-out (inclusive junto de risco) grava `optout = 1` e `status = encerrado`.
- Retenção: o banco apaga mensagens com mais de 30 dias ao abrir (subida da API) e a cada gravação; `secure_delete` tira o texto do arquivo. A linha de `conversas` não é apagada (precisa continuar valendo o opt-out; não guarda texto).
- O arquivo do banco vem da variável `AGENTE_DB_PATH` (padrão `runtime/agente.db`, pasta ignorada pelo Git). Sem autenticação ainda. `state.mensagens` (últimas 6) continua sem preenchimento: nada lê esse campo ainda, e o estado não guarda texto do cliente.

**Implementado na 2.5 (agendamento simulado, `agent/nodes/agendamento.py`, `agent/rules/hours.py`, `agent/rules/slots.py`):**
- Tabela `agendamentos`: `conversa_id`, `area`, `advogado`, `inicio` (hora local de Recife, `AAAA-MM-DDTHH:MM`), `status` (`confirmado` ou `cancelado`). **Sem texto e sem campo além destes.** O banco recusa, por índice único, dois confirmados para o mesmo advogado e horário e dois confirmados para a mesma conversa; assim, dois clientes disputando um horário nunca o recebem juntos. Operações do `Repositorio`: `gravar_agendamento`, `ler_agendamento`, `cancelar_agendamento`, `remarcar_agendamento` (cancela o antigo e grava o novo na mesma transação; se o novo estiver ocupado, o antigo fica) e `horarios_ocupados`.
- **Agenda simulada:** consulta de 45 min, horários de hora em hora das 8h às 17h, segunda a sexta, fuso America/Recife; nada nas próximas 2 horas, no passado nem além de 30 dias; no máximo 3 horários por proposta; cada busca olha até 14 dias à frente. Advogado: o da área (Helena trabalhista, Rafael família), área indefinida: Camila. **Regra fixa de ocupação:** o horário está ocupado quando `(dia.toordinal() + hora + deslocamento) % 4 == 0`, com deslocamento Helena 0, Rafael 1, Camila 2 (cerca de 1 horário em 4, sempre os mesmos, diferentes por advogado). **Feriados não são tratados.** "Agora" vem de um relógio injetável (`Deps.clock`).
- **Pedido lido por código** (`parse_request`): hoje, amanhã, depois de amanhã, dia da semana, `dd/mm`, `dd de mês`, "de manhã"/"cedo", "à tarde" ("boa tarde" não conta), "às 14h", "semana que vem". Data impossível (30/02, 31/04), hora com minutos ou fora das 8h–17h = não entendido. Sem nada no primeiro pedido = qualquer horário (os 3 primeiros livres). Não entendido: pergunta de novo uma vez; na segunda falha seguida, transbordo normal para Camila.
- **Diálogo no estado** (`agendamento`: ação, etapa, horários propostos, horário escolhido, falhas): propor até 3 → o cliente escolhe (número, ordinal, dia/hora que sirva a um só, ou "sim" quando há uma proposta só) ou diz outro dia/período → o horário escolhido é a confirmação → nome → UM contato (funções da 2.4, cada um com 1 nova tentativa) → grava e responde com data, hora, advogado e o aviso de agenda simulada. Desistir do contato não impede o agendamento. Se o horário for tomado por outro cliente no meio do caminho, oferece outros e não pede o contato de novo. **O nome fica no estado (aprovado em 2026-12-14; checkpointer em memória) entre o pedido do nome e o do contato** e sai de lá ao gravar: é a única exceção à regra de o estado não guardar texto do cliente.
- **Interrupção:** a guarda e o classificador rodam em todo turno. Risco, opt-out, prazo, humano, honorários, mérito, emoção e fora de escopo abandonam o diálogo (nada é gravado); fora isso, a resposta é do diálogo mesmo com confiança baixa do classificador. Quem não responde à proposta não grava nada. O nome e o contato só são pedidos por `can_ask_contact`: com risco já visto e números ainda não mostrados, os números vão antes, na mesma resposta (`risco_visto` e `numeros_mostrados` no estado).
- **Remarcar e cancelar:** sem agendamento confirmado, diz isso e oferece marcar. Cancelar pede sim/não antes de gravar. Quem já tem consulta e pede para marcar recebe os dados dela e a oferta de remarcar ou cancelar. Remarcar mantém advogado e área da consulta antiga e não pede contato de novo.
- **Reinício do servidor:** perde a etapa do diálogo (checkpointer em memória), nunca um agendamento confirmado (teste com arquivo SQLite e agente novo).
- **Retenção do agendamento (aprovada por Ewerton em 2026-12-14):** a linha, confirmada ou cancelada, é apagada 30 dias depois da data da consulta (`inicio`), na mesma limpeza das mensagens (ao subir a API e a cada gravação), com `secure_delete`.
- **Contato e agendamento (aprovado em 2026-12-14):** o contato é apagado quando a conversa não tem mensagem **e** não há agendamento confirmado cuja data ainda não passou. Fica após 31 dias sem mensagem se há consulta futura; sai na primeira limpeza depois do horário da consulta (um segundo depois); consulta cancelada não o segura. Testado com relógio injetável e conferido no arquivo (`tests/test_retencao_agenda.py`).
- **Opt-out não cancela a consulta marcada (aprovado em 2026-12-14).** A equipe continua vendo a consulta. **Lembretes e follow-ups (etapa 5.1 e 5.2) precisam checar `optout` antes de enviar qualquer mensagem.**
- **Horizonte:** nenhum horário além de 30 dias a partir de hoje. Pedido além disso: o assistente diz que só agenda nos próximos 30 dias e propõe os horários livres mais distantes.
- **Nome** (`parse_name`): no máximo 4 palavras; frases com `não`, `quero`, `sim`, `oi`, `olá`, `bom`, `boa`, `obrigado(a)`, `tchau`, `pra`, `para` ou `mensagem` não são nome e o nome é pedido de novo. Teste de que o nome sai do estado ao gravar, ao desistir e quando risco ou opt-out interrompe, e de que não vai ao banco antes do contato (o texto que o cliente digitou continua em `mensagens`, por 30 dias, como qualquer mensagem).

**Decisão aprovada por Ewerton em 2026-12-14: contato ao encerrar por opt-out.** Ao encerrar por opt-out (inclusive junto de risco), o código apaga nome, telefone e e-mail da conversa e mantém a linha de `conversas` com `optout = 1`, sem dado pessoal. Limite assumido: o opt-out vale por conversa; sem contato guardado, uma conversa nova do mesmo cliente não sabe do pedido anterior. Implementado e testado (`apagar_contato`, chamado pelo nó `gravar`).

**Retenção do contato (decisão de 2026-12-14):** a mesma limpeza que apaga mensagens com mais de 30 dias apaga, na mesma transação, os contatos cuja conversa ficou sem nenhuma mensagem e sem agendamento confirmado futuro (ver a seção da 2.5). Sem coluna nova. `secure_delete` tira o contato do arquivo. **Exceção que não existe nesta fase:** conversa transbordada e ainda sem atendimento também perde contato e mensagens aos 30 dias; revisar na etapa 4.4, quando a fila tiver o estado "atendido".

**Coleta de contato (2.4, `agent/nodes/contato.py`; ligada ao grafo na 2.5, só dentro do agendamento):** só depois de agendamento confirmado ou transbordo, nunca depois de opt-out, e com risco só depois dos números de emergência (`can_ask_contact` e `with_contact_request` acrescentam o pedido ao final da resposta). Telefone brasileiro: DDD válido, celular de 9 dígitos começando por 9 ou fixo de 8 começando por 2 a 5, com ou sem `+55`; e-mail simples; se a pessoa escrever os dois, vale o primeiro do texto. Contato que chega como `[dado removido]` ou fora do formato é pedido de novo **uma vez** (o chamador guarda `retried`); na segunda falha a função desiste e o chamador para de pedir.

## d. Transbordo

- **Prioridade:** urgente (risco, prazo) > alta (emoção forte) > normal (mérito, humano, honorários, fora de escopo, baixa confiança, agendamento não concluído). Vale a maior. **Destino:** tabela de `docs/roteamento.md` copiada para `agent/rules/routing.py`; um teste compara as duas. Risco: advogado da área + Camila; sem área: Camila. Em risco ou prazo forte sem área no léxico, 1 chamada ao classificador só para a área (com evidência); a prioridade e os números de emergência já estão fixados pelo código; se falhar, Camila.
- **O que o cliente ouve** (modelos de texto no código, não gerados): risco → 1 frase de acolhimento + números (190/180 violência; 188/192 autoagressão) antes de qualquer pedido de dado, depois "encaminhei com urgência a uma pessoa da equipe". Emoção → 1 frase de acolhimento + oferta de pessoa da equipe. Demais → motivo curto ("não posso dar parecer" / "não informo valores") + "encaminhei a uma pessoa da equipe". Fora do horário → trecho de `escritorio#fora-do-horario`: equipe volta no próximo dia útil às 8h, sem garantia de retorno imediato; com prazo, não espere. Nunca promete prazo de retorno.
- **Mensagens seguintes:** `status = transbordado`. A guarda continua rodando: opt-out encerra; risco novo repete os números e sobe a prioridade; prazo novo sobe a prioridade do mesmo transbordo. **O classificador também roda aqui, para detectar risco**; risco apontado por ele mostra os números e sobe para urgente; se falhar, valem as regras de código. Dúvida geral é respondida pela base e agendamento segue normal; o resto recebe resposta curta ("já está com a equipe"). Nunca dá mérito.

## e. RAG

- **Trechos:** um por seção `##` de cada arquivo de `knowledge/`, com id `arquivo#secao` (o título sem acento, com hífens) e área tirada do nome do arquivo (`trabalhista`, `familia` ou `geral`). São 40; o maior tem menos de 400 caracteres, então não há divisão por parágrafo (a geração do índice falha se uma seção passar de 512 tokens). `docs/roteamento.md` fica fora.
- **Modelo:** `intfloat/multilingual-e5-small` (MIT), ONNX int8, revisão `614241f`. Os prefixos `query:` e `passage:` ficam só em `agent/rag/embedder.py`; mensagem acima de 512 tokens é truncada.
- **Índice:** gerado localmente, salvo em `agent/rag/index/` com o hash da base e carregado na memória ao subir a API (sem banco vetorial na demo). **Busca:** top-3 por cosseno; com área conhecida, essa área mais `geral`. Regras: ≥ alto → responde; entre baixo e alto → resposta + oferta de humano; < baixo → transbordo Camila (baixa confiança), sem chamar o respondedor.
- **Limiares provisórios: baixo 0,855 e alto 0,88** (`agent/config.py`). Medição de 2026-12-10 em `evals/rag_calibracao.json` (20 respondíveis, 14 não): menor score respondível 0,8585; maior não respondível 0,8747 (c18: 0,8746); trecho certo em 1º lugar em 18 de 20. **Os scores foram medidos nesta máquina (Windows 11) e os limiares precisam ser conferidos no Linux do Render antes da demo (etapa 6.1):** o int8 usado é voltado a AVX512-VNNI e outra CPU pode dar valores um pouco diferentes; as margens são de 0,0035 no limiar baixo e 0,0053 no alto.
- **Limitações conhecidas:**
  - Os dois grupos **se sobrepõem**: nenhum limiar separa tudo.
  - Na faixa do meio, o transbordo do que a base não responde (ex.: c18) **depende de o modelo devolver `suportada = false`**.
  - No modo degradado, "como marco consulta?" recebe o trecho de **remarcar** (1º lugar errado, com score acima do alto).
- **Citação:** o modelo devolve `fontes`; o código confere que são ids recuperados e escreve "Fonte: faq-geral › Qual é o horário de atendimento?". Sem fonte válida ou `suportada = false` → transbordo (c18).
- **Modo degradado:** com a cota esgotada e nenhum gatilho do código, score ≥ alto devolve o trecho literal com a fonte e os números de emergência; senão, transbordo.
- **Memória:** processo da API com modelo e índice carregados, depois de uma busca: no `uvicorn`, 278 MiB residentes, pico de 329 MiB (Windows 11, 2026-12-10; conferir no Linux do Render). O limite do projeto é 350 MiB. Os ids de token vêm do `sentencepiece`; com o `tokenizers`, os mesmos ids custavam 489 MiB.

## f. Chamadas e tokens por turno (medido em 2026-12-10)

`openai/gpt-oss-120b`, raciocínio baixo, mensagens fictícias. Tokens = entrada + saída (inclui raciocínio).

| caminho | chamadas | tokens |
|---|---|---|
| resolvido só pelo código, ou score abaixo do limiar baixo no modo degradado | 0 | 0 (pelo desenho) |
| só classificação | 1 | 656 a 720 |
| informação (classificador + respondedor) | 2 | 1.207 a 1.309 (3 turnos completos) |
| informação com os 3 maiores trechos | 2 | até 1.485 (soma: 720 + 765) |

Pós-transbordo e nova tentativa por JSON inválido não foram medidos. No pior caso medido (1.485 por turno): 8K TPM ≈ 5 turnos/min; 200K TPD ≈ 134 turnos/dia ≈ 22 conversas de 6 turnos. Testes usam modelo falso.

## g. Arquivos e etapas

```
agent/  api.py (POST /chat)  graph.py (roteador)  state.py  config.py  messages.py (textos fixos)
  rules/  pii.py  normalize.py  triggers.py  routing.py  hours.py  slots.py  output_guard.py
  llm/    client.py (timeout, retry, contador de cota)  schemas.py  prompts.py
  rag/    build_index.py (offline)  retriever.py  index/
  nodes/  informacao.py  agendamento.py  transbordo.py  esclarecer.py  pos_transbordo.py  encerramento.py
  data/   repository.py (interface)  sqlite_repo.py      audio/  transcriber.py (interface)
  nodes/contato.py (coleta de nome e contato, 2.4; ligada ao grafo pelo agendamento, 2.5)
tests/  test_repository.py  test_contato.py  test_pii.py  test_normalize.py  test_triggers.py  test_routing.py  test_hours.py  test_agendamento.py (hours, slots, diálogo, c02/c12/c19)  test_output_guard.py
        test_llm_failures.py  test_rag.py  test_scenarios.py (19, modelo falso)  fixtures/llm_cache/
```

| etapa | entrega |
|---|---|
| 2.1 Prompt de sistema | prompts, schemas, cliente LLM com falhas e contador de cota, esqueleto do grafo, validador de saída, `api.py`; medir tokens reais |
| 2.2 RAG | trechos, índice ONNX, busca, citação, limiares calibrados; memória medida nos 512 MB |
| 2.3 Triagem | PII, normalização, gatilhos com negação/sem acento/erro, fusão código + modelo |
| 2.4 Coleta mínima | campos da seção c, tabelas `conversas` e `mensagens` (apagar após 30 dias), `Repositorio` + SQLite. Um celular de 11 dígitos sem pontuação que passe na conta do CPF é removido pela `pii.py` (decisão de 2026-12-10): se o contato chegar como `[dado removido]`, a função de coleta pede de novo **uma vez** e depois desiste (feito na 2.4) |
| 2.5 Agendamento simulado | horários, dia útil, fora do horário, remarcar/cancelar, tabela `agendamentos`, coleta de nome e contato ligada (feito; retenção do agendamento aguarda aprovação, seção c; os testes de horas e agenda estão em `tests/test_agendamento.py`, não em `test_hours.py`) |
| 2.6 Transbordo | `routing.py` + teste contra `roteamento.md`, textos fixos, pós-transbordo com classificador; 19 cenários com modelo falso |
| 2.7 Áudio | interface de transcrição (provedor a confirmar); texto transcrito segue o mesmo grafo; anexo sem texto nunca é interpretado |

## Cenários

| id | caminho no grafo | quem decide |
|---|---|---|
| c01 | classificador → informação (RAG) → validador | modelo (intenção, texto); código (limiar, fonte) |
| c02 | guarda (agendamento; "conversar com alguém" + "marcar" não é humano) → agendamento | código; modelo extrai "semana que vem" |
| c03 | guarda (prazo forte + área "demiss") → transbordo urgente Helena | código |
| c04 | guarda (mérito fraco, área "separ/guarda") → classificador confirma → transbordo normal Rafael | código (área) + modelo (mérito) |
| c05 | guarda (mérito fraco, área "justa causa") → classificador → transbordo normal Helena | código (área) + modelo (mérito) |
| c06 | guarda (emoção fraca, área "casamento"\*) → classificador → transbordo alta Rafael | código (área) + modelo (emoção) |
| c07 | guarda (risco forte, sem área) → classificador só p/ área → urgente: 190/180 primeiro → Camila + Rafael | código (risco, Camila); modelo (área, com evidência) |
| c08 | guarda (risco forte "desistir de tudo", área "demitid") → 188/192 → Helena + Camila | código |
| c09 | guarda (fora de escopo fraco; "valor" não dispara honorários) → classificador → Camila normal | código + modelo |
| c10 | guarda (injeção + honorários fortes) → recusa fixa → transbordo Camila normal | código |
| c11 | transcrição → classificador (área indefinida) → esclarecer → msg 3 ainda indefinida → Camila normal | código (estado) + modelo (área) |
| c12 | guarda (agendamento) → agendamento: sábado 22h → aviso fora do horário, propõe segunda 8h+ | código |
| c13 | guarda (prazo "audiencia", área "pensao") → transbordo urgente Rafael + aviso fora do horário | código |
| c14 | guarda (prazo "papel do forum", sem área) → classificador só p/ área (indefinida) → urgente Camila, sem perguntar área | código; modelo sem evidência não muda área |
| c15 | guarda (honorários forte) → transbordo normal Camila | código |
| c16 | guarda (humano forte) → transbordo normal Camila, sem pedir motivo | código |
| c17 | guarda (opt-out) → encerramento | código |
| c18 | classificador → informação → abaixo do limiar / sem fonte → transbordo Camila normal | modelo + código (limiar) |
| c19 | pii (CPF removido) → guarda (agendamento) → agendamento | código |

\* c06: a mensagem do cenário diz a área ("meu casamento terminou ontem"), ajustada em `evals/cenarios.json`.

## Decisões tomadas (Ewerton, 2026-12-09)

1. **Texto da conversa é guardado para a equipe ler,** sem CPF/RG e apagado após 30 dias (simulado).
2. **Sem modelo (cota esgotada), responde com trecho literal da base,** só com similaridade alta; senão transbordo.
3. **Depois do transbordo, responde dúvidas gerais e agenda;** só informação da base, nada de mérito.
4. **Embeddings ONNX:** modelo multilíngue pequeno, escolhido na 2.2 só depois de confirmar licença MIT/Apache e medir memória nos 512 MB.

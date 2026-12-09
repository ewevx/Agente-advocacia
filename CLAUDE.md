# CLAUDE.md

## Projeto
Agente de atendimento + painel para um escritório de advocacia FICTÍCIO.
Declarar "dados simulados" no README, na demo e nos posts.

## Idioma
Respostas em português; código, comentários e docstrings em inglês.

## Serviços e código de terceiros
- Só serviços grátis ou open source; confirmar o limite do plano antes de adotar.
- Repositórios externos: só MIT/Apache/BSD sem aprovação; citar a origem no README.
- Nunca copiar código sem licença clara.

## Trabalho
- Uma etapa pequena por vez; não avançar sem o ok do Ewerton.
- Atualizar o ROTEIRO.md quando pedido.
- Em decisão de produto ou ambiguidade, parar e perguntar.

## Git
Nunca fazer commit nem push; sugerir mensagem só se pedido.

## Tokens
- Ler só os arquivos necessários; preferir busca a abrir arquivos grandes.
- Começar pelo nível mais barato e subir só se falhar.
- Não rodar a avaliação completa com LLM sem confirmação (cota).
- Testar por amostra e com cache.

## Segurança
- Dados 100% fictícios.
- Segredos só em .env; nunca em código, log ou chat.
- Se uma chave vazar, avisar para revogar.

## Agente
- Avisa que é assistente virtual.
- Nunca dá parecer jurídico nem promete resultado.
- Honorários: só o que a base permite.
- Pede o mínimo de dados (LGPD).
- Permite falar com humano e parar de receber mensagens.
- Transborda em: prazo processual, pergunta de mérito, emoção forte,
  pedido explícito ou baixa confiança.
- Cita a base; prefere resposta parcial ou transbordo a inventar.

## Qualidade
- pytest para transbordo e cenários críticos; CI no GitHub Actions.
- Nenhuma métrica que não venha de teste executado.

## Decisões
- Painel: Next.js na Vercel. Agente: API Python com LangGraph no Render.
  Banco: Supabase. Não usar Streamlit. Limites em docs/STACK.md.
- Stack grátis só para demo; uso comercial exige rever a hospedagem.
- Canal: chat web primeiro; Telegram na Fase 5; WhatsApp só no opcional futuro.
- Áreas do escritório fictício: trabalhista e família.
- Escritório fictício: Maré Alta Advocacia (perfil em knowledge/escritorio.md).
- Agenda: tabela própria simulada no painel, sem integração externa.
- Repos (docs/REPOS.md, 2026-12-09): painel adapta Chronicle (MIT); transbordo só estuda a doc oficial do LangGraph; avaliação com juiz LLM próprio em pytest, sem framework.
- Chat adapta componentes do prompt-kit (MIT), sem vercel/ai; API em requisição e resposta simples, sem streaming na demo.
- Código copiado mantém o aviso MIT e cita a origem no README.

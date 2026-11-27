# STATUS — arquitetura e features implementadas

Retrato do estado **atual** do sistema, não histórico. Para o "como chegamos
aqui" (achados, decisões, números medidos), o documento é o diário do projeto —
este aqui é o resumo estrutural que ele não é. Fonte de verdade normativa
continua sendo `SPEC-tutor-alemao-v2.md`; decisões finais (não reabrir) estão
listadas no §9 de `ARCHITECTURE.md` (que, fora isso, é um documento de
*design* da Fase 0, anterior a qualquer código — não descreve o estado atual).

## O que é

Tutor de conversação em alemão por voz (B2→C1) integrado ao deck de Anki do
usuário (6 932 notes, 213 mil revisões, FSRS ativo), rodando local/free-tier
com **restrição dura de custo zero**. Sessões de ~10–15 min por voz (Gemini
Live API via Pipecat), avaliadas de forma assíncrona depois, com pedagogia
dirigida por estado relacional em SQLite — nunca pelo LLM.

## Teses não-negociáveis (SPEC §2 / diário do projeto)

- O LLM é a **boca** do tutor, não o tutor — inteligência pedagógica mora em
  estado estruturado, injetado no prompt e atualizado depois da sessão.
- Estado é **SQLite relacional**, nunca RAG sobre transcrições.
- O modelo que conversa **≠** o modelo que avalia; avaliação é assíncrona.
- Anki é dono do agendamento (FSRS); o tutor nunca reescreve intervalos, só lê.
- Nenhum segundo scheduler SRS.

## Camadas e módulos (`tutor/`)

| Camada | Módulos | Responsabilidade |
|---|---|---|
| **Config/estado** | `config.py`, `state/db.py`, `state/queries.py`, `state/profile.py` | Settings via `.env` (Pydantic, segredos como `SecretStr`); migrations SQLite (61 hoje); queries das Listas A/B/C; perfil do usuário (9 chaves, validação nenhuma) |
| **Anki** | `anki/reader.py`, `parser.py`, `ingest.py`, `connect.py`, `backup.py`, `queue.py`, `write.py`, `gate.py` | Leitura segura do `collection.anki2`; parser do campo `Front`; AnkiConnect (protocolo v6, aborta se mudar); backup verificado por leitura de volta (TTL 12h); fila de candidatos a card; única rota de escrita (5 condições, `--dry-run` default); gate de plausibilidade por pal/s (piso, não garantia) |
| **Planner** | `planner/agenda.py`, `gramatica.py`, `orcamento.py`, `particao.py`, `prompt.py`, `queries.py` | Monta a agenda do dia (Listas A/B/C); escolhe tópico de gramática (17 tópicos, sem FSRS próprio — 3 linhas de intervalo); orça o bloco de drill em **tarefas**, não tempo; monta o prompt de sistema (perfil + fatos de memória + agenda) |
| **Voz** | `voice/live_backend.py`, `processors.py`, `devices.py`, `stereo.py`, `bargein.py`, `keepalive.py`, `latency.py`, `interfaces.py` | Pipeline Pipecat + Gemini Live API; seleção de dispositivo por nome+host API (WASAPI in, WASAPI estéreo out); duplicação mono→estéreo na saída; truncamento de texto em barge-in; carimbos de latência por etapa |
| **Sessão** | `session/runner.py`, `parada.py`, `canal.py`, `aovivo.py`, `legenda.py`, `fronteira.py`, `quota.py`, `experimento.py`, `hesitation.py`, `pos.py`, `replay.py`, `harness.py`, `loopback.py`, `latency.py`, `persist.py`, `fluency.py` | Orquestra a sessão ao vivo; encerramento cooperativo via laço de eventos (não sinal cru); canal `live.jsonl` (evento a evento, dica nunca autoridade); interruptor de legenda ao vivo (spans, `off/on/mista`); fronteira de bloco (marca dita); quota de fala por bloco; lote pós-sessão zero-API; contra-regressões de verbosidade/inteligibilidade |
| **Avaliador** | `evaluator/segments.py`, `engines.py`, `judge.py`, `contract.py`, `divergence.py`, `production.py`, `qualidade.py`, `echo.py`, `recasts.py`, `ancoragem.py`, `languagetool.py`, `congelados.py`, `runner.py`, `prompts.py`, `text_fluency.py` | Corta segmentos por `vad_segments` (Silero, ao vivo); duas engines (Groq + Gemini) sobre o mesmo áudio; I-1/I-2/I-3 (contrato: nunca veredito sem transcript verbatim no turno); eixo de produção (`vivos`, append-only); ancoragem em pal/s (eixo paralelo, 3 estados); LanguageTool como etapa 1; extração de fatos de memória no fim |
| **Memória** | `memory/facts.py`, `extract.py` | `bruno_facts`: extração por LLM (1 chamada Gemini/sessão), seleção com rodízio por domínio, promoção `provisorio→confirmado` por reencontro (gatilho estreito, de propósito) |
| **UI/GUI** | `ui/servidor.py`, `dashboard.py`, `read.py`, `estilo.py` | `ThreadingHTTPServer` stdlib em `127.0.0.1`, sem dependência nova; 7 páginas (`/`, `/sessao`, `/perfil`, `/transcript`, `/fila`, `/comecar`, `/estilo`); toda conexão da GUI é `query_only` (exceção: edição de perfil); UI só lê **view**, nunca tabela |
| **Sandbox** | `cli/sandbox.py`, `voice/texto_backend.py`, `voice/ferramentas.py`, `session/turno.py`, `session/sandbox_runner.py` | O aluno simulado conversando em alemão com a **mesma** tutora (mesma Live API, mesmo modelo, mesmo prompt, mesma modalidade de áudio), com o aluno digitando em vez de falando; banco SEPARADO (`data/sandbox/`), sessões não avaliáveis por construção e excluídas de qualquer braço do experimento (migration 0060) |
| **Swarm de sondagem** | `scripts/sonda_vez.py` | Vários agentes auditores conversando com a tutora, cada um sondando uma regra do `_METODE`. Isolados por CAMINHO (`TUTOR_SANDBOX_DIR`, um banco por sonda) e **serializados por lock** — o caminho separa os arquivos, mas a cota da Live API é uma só e é a do Bruno. O produto de uma sonda é o achado com evidência literal; consertar prompt é bump de `formato_versao`, logo decisão dele |
| **CLI** | `cli/main.py`, `session.py`, `evaluate.py`, `gramatica.py`, `memoria.py`, `latency.py`, `harness.py`, `dash.py`, `gui.py` | Typer; ponto de entrada `tutor` |

## Features implementadas (por área)

**Anki**
- Espelho local read-only, sync sob demanda (exige Anki fechado)
- Listas A (vencendo), B (leeches), C (vocabulário morto, métrica-mestre)
- Fila de candidatos a card com aprovação humana no terminal, gate de pal/s,
  detecção de eco (v1 e v2), avisos de qualidade de card
- Escrita real: 1 note escrita até hoje, sempre `--escrever` explícito,
  subdeck `Tutor::Eingang`, backup verificado antes

**Sessão de voz**
- Loop completo Gemini Live API + Pipecat, mic/saída calibrados por
  nome+host API (não índice)
- Dois formatos de sessão: controle e `dois_blocos` (`v6` atual — a tutora
  não encerra mais sozinha, e o `_METODE` ganhou as 4 cláusulas de resistência
  a pedido que o swarm de sondas mediu como furos em 2026-09-08)
- Encerramento cooperativo via `session/parada.py` (pedido entregue ao laço
  de eventos com `call_soon_threadsafe`, não `KeyboardInterrupt` cru)
- Legenda ao vivo opcional, com medição de adiantamento texto↔áudio
- Canal `live.jsonl` ao vivo, consumido pela GUI por SSE
- Reconstrução de sessão a partir do canal quando ela não chega ao banco
  (`scripts/reconstruir_do_canal.py`), com procedência declarada

**Avaliação**
- Pipeline assíncrono pós-sessão: recorte por VAD → duas engines de
  transcrição → julgamento de erro → eixo de produção (`vivos`)
- Contrato I-1/I-2/I-3 (verbatim obrigatório, concordância de duas engines,
  divergência preservada) como código testado, não convenção
- Guarda contra avaliar sessão sem segmentos de VAD (`SessaoNaoAvaliavel`) —
  não fabrica veredito de sessão não medida
- Eixo paralelo de ancoragem por pal/s (`ancorado` / `acima_do_corte` /
  `desconhecida`)
- Extração de fatos de memória acoplada ao fim da avaliação

**Pedagogia**
- Agenda diária combinando Listas A/B/C + tópico de gramática elegível
- Orçamento de drill em tarefas (10), não em tempo
- Quota de fala por bloco medida contra fronteira real (marca dita), com
  piso de 60% fora do drill (drill não tem piso calibrado)
- Memória de fatos sobre o usuário, injetada no prompt com rodízio por
  domínio, com promoção por reencontro

**Sandbox (sondagem do prompt)**
- `tutor sandbox` deixa o aluno simulado conversar com a tutora turno a turno, para atacar as regras do `_METODE` de propósito (pedir a regra, falar português, produzir erro de caso limpo) — coisas que quem está aprendendo não faz
- Isolamento por CAMINHO, não por flag: banco copiado, e o `data/tutor.db` nunca é aberto para escrita
- Custo declarado ANTES do gasto, teto em turnos que recusa de verdade
- Nada acústico está ao alcance, e o comando diz isso em toda saída

**GUI**
- Dashboard cego por padrão (`--reveal` para ver alemão de estudo)
- Painel de sessão ao vivo: legenda, marca, tarefa, encerrar, avaliar —
  cada um gated pelo estado real do processo/sessão
- Fila de cards somente-leitura (decisão continua no terminal)
- Página de perfil com validação campo a campo e "uso no prompt"
- Onboarding (`/comecar`): Anki, chaves, áudio

**Latência**
- Instrumentação por etapa (rede/modelo, fila de saída, etc.), runs
  comparáveis só sob a mesma config (`latency compare` recusa configs
  incompatíveis)

## O que é deliberadamente NÃO implementado

- Scoring de pronúncia (fora de escopo, SPEC §12)
- Segundo scheduler SRS / cronograma paralelo
- RAG sobre transcrições como memória primária
- Avaliação em tempo real durante a conversa
- Validação de formato nas chaves de API (`GEMINI_API_KEY` etc.) — a API
  decide, o projeto não valida formato
- Regeneração offline de `vad_segments` para sessões reconstruídas do canal
  (possível, não feita — decisão pendente do Bruno)
- 2 de 9 chaves de perfil (`lingua_materna`, `objetivo_nivel`) gravadas mas
  não lidas pelo prompt — aguardando o próximo bump de `formato_versao`

## Números de hoje (conferir com os comandos — diário do projeto envelhece rápido)

- 61 migrations · 76 arquivos de teste · **1 072 passam, 0 falham**. As 4
  falhas pré-existentes (contagem do banco real travada como invariante)
  foram atualizadas em 2026-09-08 com autorização do Bruno; uma delas
  (`test_legenda_spans`) deixou de afirmar uma lista e passou a afirmar o
  mecanismo — ver o topo do diário do projeto
- Coorte congelada `2026-08-04`: denominador **1 678**; `vivos` é
  append-only e só cresce
- Coleção Anki: 6 932 notes, 1 escrita pelo tutor
- 21 sessões de voz realizadas (id máximo 22 — a 14 nunca existiu; a 20 e a 22
  são tocos de ~3 min, `interrupt`); `vivos` = **63** (coorte `2026-08-04`,
  3,8% da coorte de 1.678 — 1.615 ainda mortos, 96,2%)
- Sessões de **sandbox** (`data/sandbox/` e `data/swarm/*/`), que não contam
  para nada disto por construção — banco separado e excluídas dos braços
- Vazamento de alvo, DEPOIS da auditoria à mão: **31 de 161 alvos de
  produção (19,3 %)**, dos quais **21 forçados**; e **19 dos 63 `vivos`
  (30,2 %)** são itens que a tutora disse primeiro na mesma sessão em que
  contaram. Os 41 crus do instrumento são piso, não taxa. **O `_METODE` v6
  (2026-09-08) endereça o vazamento no prompt; o drill pode usar qualquer
  item, por decisão do Bruno**

Para números exatos e atuais, rode: `tutor status`, `tutor cohort status`,
`tutor axes`, `tutor anki sync` + `tutor anki dead-vocab`.

## Estrutura exata do system prompt (`planner/prompt.py`)

`build_system_prompt(con, agenda, fatos, topico_gramatica)` (chamada em
`session/runner.py:247`) concatena, com `"\n\n".join`, as seções abaixo **na
ordem em que aparecem** — a ordem é significativa: `_einstieg_de` fica por
último de propósito, porque é a seção mais próxima do turno gerado (F2.13.a —
vazar um alvo ali contamina a elicitação). O resultado inteiro vai para
`GeminiLiveLLMService.Settings(system_instruction=...)`, ou seja, é enviado
**uma vez**, no início da conexão da Live API — não é remontado turno a turno.

1. **`_PAPEL`** (fixo) — define o papel: professora de alemão como língua
   estrangeira, não parceira de conversa genérica, com agenda e critério de
   parada próprios.
2. **`_perfil_de(con)`** — lido da tabela `profile` (nunca hardcoded, exceto
   fallback literal se a chave faltar). Nome/L1/nível + até 4 blocos
   condicionais: formação, situação de vida, temas de interesse (técnicos/
   acadêmicos/lazer, concatenados com `·`), objetivo de carreira, registro.
3. **`_gedaechtnis_de(fatos)`** *(só se `fatos` não vazio)* — "Was du über ihn
   weißt": fatos `confirmado` (tratados como sabidos) e `provisorio` (só
   perguntáveis, nunca afirmados) vindos de `facts.para_revisitar_espalhado`
   (rodízio por domínio, teto `N_FATOS_NO_PROMPT = 5`), com as regras
   contáveis (≥2 pontos se houver ≥2 utilizáveis, domínios diferentes se
   houver ≥2 domínios, sempre pergunta que avança a conversa).
4. **`_aquecimento_de(topico)`** *(só se há bloco de gramática hoje)* —
   anuncia o primeiro bloco (3–5 min, quem fala é o aluno) e a marca literal
   de transição (`MARCA_AQUECIMENTO_DE`).
5. **`_grammatik_de(topico)`** *(idem)* — tópico do dia (1 de 17), a tarefa
   imperativa correspondente (`_TAREFAS_DE[topico]`), e 6 regras numeradas:
   orçamento em **tarefas** (não minutos, `orcamento.TAREFAS_ALVO`), continuar
   com itens novos quando a primeira rodada acabar, nunca explicar/dar regra,
   marcações literais obrigatórias (`Aufgabe N:`, `Richtig:`, `Korrekt.`),
   esperar resposta antes de prosseguir, autoavaliação `sicher`/`unsicher` no
   fim, e a marca literal de fechamento (`MARCA_DE`).
6. **`_gespraech_de()`** *(idem)* — anuncia o terceiro bloco (conversa livre,
   sem tarefas nem fim definido), remete às regras de memória de cima.
7. **`_agenda_de(agenda)`** — duas listas de vocabulário-alvo com instruções
   **opostas**: produção (`cohort`/`due`/`dead_vocab` — nunca dizer a
   palavra primeiro) e `_verstehen_de` (compreensão — a tutora **deve** usar
   essas palavras, com 3 regras contáveis: ≥3× cada, ≥1 pergunta que dependa
   da palavra, nunca 2 alvos na mesma frase).
8. **`_abbruch_de(agenda)`** — critério de saída (`ExitCriterion.describe_de()`)
   + instrução de chamar `objectives_met` uma vez ao atingi-lo e **continuar
   falando**; proibição explícita de encerrar a sessão (repetida 3x de
   propósito — é a correção do Bloco 25, sessões 12 e 15 encerravam sozinhas).
   Desde v6: a frase de relato diz só **que** o critério caiu, nunca quais
   palavras foram usadas nem «spontan angewendet» (produção é do avaliador).
9. **`_METODE`** (fixo) — método geral: elicitar não perguntar (e nunca dizer
   o alvo primeiro, nem como símile/glosa, nem fabricando pretexto — v6),
   recast nunca regra/metalinguagem, **nenhum veredito binário de forma mesmo
   sob pedido** (v6), prioridade sem teto fixo (o teto de 2 recasts saiu em
   v5), esclarecimento como movimento próprio (Rückfrage), prioridade a
   partículas modais, dificuldade i+1, **zero elogio vazio mesmo sob pedido**
   (v6), nunca em português, **no máximo uma Rückfrage de verdade por turno**
   (v6, contável — as retóricas não contam).
10. **`_einstieg_de(agenda)`** (fixo, `agenda` não usado — F2.13.b: os lemas
    ficam só na seção 7) — instrução de abertura sem saudação, pergunta
    concreta sobre o dia/trabalho do aluno. **Última seção**, de propósito.

Seções 4–6 só entram quando há tópico de gramática no dia (sessão
`dois_blocos`); numa sessão de formato livre o prompt salta direto de 3 para 7.

### O que mais vai na chamada à API (fora do texto do prompt)

- `GeminiLiveLLMService.Settings`: `model=settings.gemini_model_live` (sem
  default — falha alto se não configurado em `.env`), `voice="Charon"`,
  `language="de-DE"`, `vad=` (ver abaixo).
- `vad`: por padrão `None` — a Live API decide o fim de turno com a
  sensibilidade default dela (o Silero local roda em paralelo, mas é só
  **observador**, nunca decide fim de turno — F3.1). Configurável por
  `server_end_sensitivity` (`low`/`high`) e `server_silence_duration_ms`.
- `tools`: **uma** função exposta ao modelo, `objectives_met(objectives_met:
  bool, summary_de: str)` — relata que o critério de saída foi atingido e
  devolve `session_continues: true`; **não encerra a sessão** (esse poder foi
  removido no Bloco 25). As outras três ferramentas do desenho original do
  `ARCHITECTURE.md` §6 (`mark_item_produced`, `log_error`, `log_lexical_gap`)
  **não existem** — escrever estado a partir do caminho ao vivo é proibido por
  D-2/D-3; nada do que o tutor diz ao vivo vira `error_events` (D-3).

Ver `tests/` por asserções sobre este prompt (regras contáveis, numerais por
extenso batendo com `_ITENS_PRIMEIRA_RODADA`, ausência de lema em
`_einstieg_de`) antes de editar qualquer seção — várias delas têm teste
próprio que quebra se o texto alemão for reformulado sem atualizar a
constante correspondente.

## Stack

Python 3.12, SQLite, Typer/Rich (CLI), `pipecat-ai==1.7.0` (Gemini Live API,
Silero VAD local, `soxr`), Groq + Gemini (via `.env`, nunca hardcoded),
`faster-whisper` (fallback local), `soundcard` (loopback WASAPI),
`ThreadingHTTPServer` da stdlib para a GUI (zero dependência de framework
web). Sem lint configurado ainda.

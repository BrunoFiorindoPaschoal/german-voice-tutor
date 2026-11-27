# Fase 1 — fechamento

**Data:** 2026-08-05 · **Branch:** `fase-1-loop-de-voz` · **82 testes passando**
· migrations 1–7 aplicadas · nenhuma escrita no Anki.

Este documento tem a mesma função do `FASE-0-FECHAMENTO.md`: dizer **o que está
congelado**, **qual é a dívida conhecida** e **o que a Fase 2 pode assumir como
dado**. As decisões marcadas como finais são finais — não reabrir sem dado novo.

---

> ## ⚠️ Números da sessão 6 superados — medido em 2026-08-05/06
>
> A Fase 2 reavaliou a sessão 6 e mudou o prompt do avaliador. **Onde este
> documento cita os números abaixo, valem os da direita.** O corpo do texto foi
> deixado como estava de propósito: é registro do que se sabia então.
>
> | aqui | corrente | onde se confere |
> |---|---|---|
> | 10 `error_events` | **14** | `FASE-2-FECHAMENTO.md` §4.1 |
> | 8 de 10 com `engines_agree=0` | **13 de 13**, e depois do F2.11 **7 concordam** | §5.3 |
> | 4 erros suprimidos | **3** de tier `baixa` | — |
> | vazamento da C2 em 22% | **43%** | §4 |
> | 10 alvos produzidos | **7** produzidos, 6 da coorte, e **5** sobrevivem | §5.2 |
> | `long_pause_ms` = 700 | `inter_turn_silence_ms` = **1000** | §3 |
>
> E o mais importante: `vivos` = **5**, não 6. Ver `FASE-2-FECHAMENTO.md` §5.1
> — reavaliar a mesma sessão movia a métrica-mestre, e por isso `produced` virou
> append-only (C-15).

---

## 1. O que existe agora

Sessão de voz ponta a ponta, gravada, transcrita por duas engines, avaliada em
batch, com produção escrita no estado.

```
tutor session plan          agenda do dia, sem gravar nada
tutor session run           a sessão (Ctrl+C encerra limpo)
tutor session show <id>     turnos, alvos, produção
tutor session fluency <id>  métricas com computed_from
tutor eval run --session <id> [--dry-run]
tutor eval divergences --session <id>
tutor eval recasts --session <id>
```

Sessões reais rodadas: **6**. A 6 é a de referência — 12 min, 729 s de parede,
161 s de fala, 267 palavras.

---

## 2. Critério de saída, item a item

| # | critério | resultado |
|---|---|---|
| 1 | sessão real ≥10 min, áudio bruto salvo | **sessão 6: 12 min**, `user_raw.wav` + `bot_raw.wav` |
| 2 | falha de gravação aborta alto; sessão abortada não é avaliada | `test_falha_de_gravacao_aborta_alto`, `test_sessao_abortada_nao_e_avaliada` |
| 3 | `fluency_metrics` não-nula nos quatro campos, timing do VAD local com desconto | WPM **99,5** · pausa média **596 ms** · pausas longas **14** · turno médio **8,6** palavras · `computed_from='silero_local'` |
| 4 | item em quarentena nunca vira alvo de produção isolada | `test_alvo_em_quarentena_nunca_vai_para_o_avaliador` — `beirren` não chega nem a ser mencionado ao avaliador |
| 5 | duas engines, contrato Pydantic, ≥1 `asr_divergences` | **44 divergências** na sessão 6, 74 transcrições, 0 avaliações inválidas |
| 6 | morfologia com `engines_agree=0` não chega ao Bruno | **4 dos 10 erros** da sessão 6 foram suprimidos: `confidence_tier='baixa'`, `corrected_to_user=0` |
| 7 | ≥1 `production_event`, denominador **ainda 1.678** | **10 eventos `produced`** (6 da coorte) · denominador **1678, intocado** · **mas `vivos` = 0** — ver §4.1, é dívida aberta |
| 8 | tabela de precisão/recall dos recasts, com rótulo e ambíguos | `data/sessions/00006/recasts.md` — 4 recasts em 12 pares, **5 ambíguos** |
| 9 | tabela Live × Groq C2, com o que mede escrito em cima | `data/sessions/00006/live_vs_c2.md` — 28 divergências em 264 palavras |
| 10 | `git diff fase-0..HEAD` limpo | `addNote`/`updateNoteFields`: **0**. `ankiconnect`/`collection.anki2`: só em prosa de documentação. `INSERT INTO cohort_members`: **1, em fixture de teste** — o caminho de produção continua só `queries.py:281` |
| 11 | chamadas de API por sessão de 10 min | **38 Gemini + 37 Groq** para 12 min. Contra 500 RPD do Gemini: **~13 sessões/dia** |
| 12 | este documento + `HANDOFF-tutor-alemao-fase2.md` | ✔ |

---

## 3. O que está congelado

**D-1 a D-4 valem como escritos.** Nada na Fase 1 os contradisse.

**I-1, I-2, I-3 saíram do papel e viraram código com teste.**

- **I-1** é o schema Pydantic com `transcript_verbatim` como **primeiro campo** —
  o modelo preenche na ordem em que gera, e um schema que pedisse os erros antes
  estaria pedindo a C5. Mais a **âncora**: `evidence_de` tem de ocorrer no
  verbatim que o próprio modelo acabou de emitir, senão a alegação não vira
  linha nenhuma.
- **I-2** é `divergence.concordam()` alimentando `confidence_tier`, contra a
  `CHECK` de `error_events`. Funcionou sobre dado real na sessão 6.
- **I-3** é `asr_divergences`, preservado sempre, nunca suprimido.

**A engine 2 e o avaliador são a mesma chamada.** Não é economia de cota, é I-1:
o §10 mediu 81,0% obrigando a transcrever antes de julgar e 14,3% julgando
direto. Separar em duas chamadas produz a C5 na segunda. **Não separe.**

**Saída de áudio não usa WASAPI.** Medido de ouvido: mesmo fone, mesmo arquivo,
mesma taxa, mono a 44,1 kHz — MME limpo, WASAPI ininteligível. `devices.py` tem
duas listas de preferência (`_IN` com WASAPI primeiro, `_OUT` com ele por
último) e um teste que falha se forem reunificadas. **Não unifique.**

**O contexto da Live não nasce vazio.** `BackendConfig.kickoff_de` semeia um
turno de usuário. Sem ele o serviço libera a entrada de áudio e **não pede
inferência nenhuma** — a tutora nunca abre a boca.

**`user_tap` fica entre o agregador e o serviço.** `LLMUserAggregator` consome o
`TranscriptionFrame` sem reencaminhar; qualquer tap a montante fica vazio em
silêncio.

---

## 4. Dívida conhecida

### 4.1 `vivos` = 0 apesar de 6 itens da coorte produzidos — **BLOQUEIA a métrica**

Duas decisões colidem, e as duas são suas:

- `cohort_status` conta como vivo quem tem `times_produced_spontaneously ≥ 1`,
  ou seja, **`mode='free'`**;
- a regra do F1.6 diz **na agenda → `elicited`**.

O planner só põe item da coorte na agenda. Logo, item da coorte **nunca** é
`free`, e `vivos` fica estruturalmente em **zero para sempre**.

Medido no deck real, hoje:

| critério de "vivo" | vivos | % de 1.678 |
|---|---:|---:|
| atual (`free_min=1`, só `mode='free'`) | **0** | 0,00% |
| se contasse **qualquer** produção | **6** | 0,36% |

Não mexi em nada. `alive_free_min` e `alive_distinct_sessions_min` estão
marcados **NÃO CALIBRADO** e a decisão é sua. As saídas possíveis:

1. o critério passa a contar `distinct_sessions_any` (uma linha em
   `queries.py`, reversível);
2. a regra de `mode` muda — mas ela é conservadora de propósito e mudá-la infla
   `free`, que é o oposto do que se quer;
3. fica como está e a coorte só se move quando existir produção fora da agenda,
   o que exige o avaliador receber vocabulário além da pauta (Fase 2).

### 4.2 O `initial_prompt` da C2 vaza para o transcript — **8 de 37 segmentos (22%)**

Em segmentos curtos ou de baixa energia, o Whisper devolve pedaços do próprio
prompt em vez de transcrição: `"Kürgiere Häsitationen"`, `"Schreibe
Häsitationen"`, `"Vielen Dank"`.

Isso é a mitigação do §10 — a que deu +10 pontos — se voltando contra nós. No
§10 cada clipe era uma frase deliberada e completa; numa sessão real, ~22% dos
segmentos de VAD são curtos, e aí o modelo cai no prompt.

Consequência prática: **contamina o I-3 com divergência falsa e derruba o
`engines_agree`.** Dos 10 erros da sessão 6, **8 saíram com `engines_agree=0`** —
e parte disso não é desacordo genuíno, é a C2 tendo alucinado naquele segmento.

Não consertei porque o conserto tem trade-off e é decisão de arquitetura:
descartar segmento cuja transcrição case com o prompt é simples, mas descarta
também fala real curta. Precisa de medição antes.

### 4.3 A evidência de produção é o lema pelado

Os 10 alvos da sessão 6 vieram com `evidence_de` = o próprio lema
(`fortschreiten <- 'fortschreiten'`), não a frase em volta. A âncora segura — os
10 estão mesmo no verbatim — mas o valor probatório é menor do que se pretendia.
A instrução do avaliador precisa pedir a **frase**, não a palavra.

### 4.4 O detector de recast continua não medido

Sessão 6: 4 recasts em 12 pares, **5 ambíguos**. `kollokation` deu 100%/100% com
n=2, o que não significa nada. O rótulo de aproximada está no topo do relatório e
**deve continuar lá** até existir fixture anotada.

### 4.5 `long_pause_ms` continua NÃO CALIBRADO

Agora há dado: 14 pausas longas em 161 s de fala, com limiar de 700 ms. É a
primeira sessão com material suficiente para calibrar. Não calibrei.

### 4.6 Menor

- `self_correction_count` e `filler_ratio` continuam NULL — o avaliador ainda
  não os preenche, embora o contrato já tenha `self_corrections`.
- Erro de categoria não-morfológica pode sair com `confidence_tier='alta'` e
  `engines_agree=0` (foi o caso de `praepositionalverb` e `kollokation` na
  sessão 6). Está conforme o I-2, que protege só morfologia. Mas evidência que
  só uma engine ouviu é mais fina que evidência que as duas ouviram.
- MME tem latência maior que WASAPI. É assunto da Fase 3.

---

## 5. Achados que valem mais que o código

**O modelo ouve o áudio; o transcript é subproduto.** Na sessão 5 você disse uma
palavra e cada engine ouviu uma coisa diferente — Live `Renten`, Groq
`Bremsen HEPA HERZ`, Gemini `Grenzen`. E a tutora respondeu **"Ach, die Bremsen
hast du repariert!"**, acertando. Nenhum transcript acertou. É a confirmação mais
concreta possível da premissa da §0, com dado desta máquina.

**Falha silenciosa foi o modo de falha dominante da fase.** Os quatro bugs que
custaram mais tempo — áudio descartado pelo portão fechado, tutora que não
abria a boca, transcript do aluno consumido pelo agregador, fala do tutor em 92
cacos — **nenhum deles emitiu erro.** Microfone, VAD, gravação e encerramento
funcionavam em todos. A lição operacional: no caminho de voz, "não deu erro" não
é evidência de nada. O que pegou os quatro foi ler o wheel instalado e medir,
nunca supor.

**O baseline do §10 não transfere direto para sessão real.** A C2 é 81,0% em
frases deliberadas e aluciona em 22% dos segmentos de fala espontânea. Baseline
medido em condição limpa é piso de laboratório, não previsão de campo.

---

## 6. O que a Fase 2 pode assumir como dado

- Coorte `2026-08-04` congelada, denominador **1678**, intocado por tudo o que a
  Fase 1 escreveu.
- `production_events` **não está mais vazia**: 10 `produced` + 10 `targeted`.
  `production_state` continua sendo view derivada — nunca escreva contador direto.
- `error_events`, `asr_transcripts`, `asr_divergences`, `evaluations` e
  `lexical_gaps` têm dado real de duas sessões.
- Um segmento de áudio por linha de `asr_transcripts`, reexecutável: os recortes
  ficam em `data/sessions/<id>/segments/` e dá para **ouvir exatamente o pedaço**
  que a engine ouviu quando um veredito parecer estranho.
- AnkiConnect continua **não instalado**. É o primeiro pré-requisito da Fase 2.

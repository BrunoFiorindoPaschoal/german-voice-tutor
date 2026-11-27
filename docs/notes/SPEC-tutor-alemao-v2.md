# SPEC v2 — Tutor de conversação em alemão (B2 → C1), integrado ao Anki

Você vai arquitetar e implementar, do zero, um tutor de idiomas por voz que se
integra ao meu deck de Anki existente. Leia este documento inteiro antes de
escrever qualquer código. Ao final, **não comece a codar direto**: primeiro me
apresente o plano de arquitetura e o schema, espere meu OK, e só então implemente
a Fase 1.

---

## 1. Contexto e objetivo

Sou falante nativo de português, nível **B2 sólido indo pra C1 em alemão**. Minha
lacuna não é gramática básica nem vocabulário de sobrevivência — é **conversação
real**: fluência sob pressão, precisão em declinação de adjetivos, uso de
Modalpartikeln, colocações naturais e registro. Leio e entendo bem; travo na
produção oral espontânea.

**Uso Anki desde que comecei a aprender alemão.** Praticamente todo o meu
vocabulário está lá, com anos de histórico de revisão. Esse deck não é um detalhe
de integração — é o ativo mais valioso do projeto e o sistema deve ser construído
em torno dele.

Já tentei usar Gemini Live / ChatGPT Voice e falham por dois motivos:

1. **Zero memória entre sessões.** Cada conversa recomeça do nada.
2. **Não assumem o papel de professor.** São interlocutores agradáveis, não
   professores. Não corrigem, elogiam genericamente, não têm agenda, não
   controlam dificuldade.

---

## 2. Tese arquitetural (não negociável)

**(a) O LLM não é o tutor. O LLM é a boca do tutor.** A inteligência pedagógica
mora num estado estruturado, fora do modelo, injetado no prompt antes de cada
sessão e atualizado depois dela.

**(b) Estado é banco relacional, não RAG.** Não faça busca vetorial sobre
transcrições. Estado pedagógico precisa ser consultado deterministicamente
("quais itens vencem hoje?") e atualizado transacionalmente. SQLite.

**(c) O modelo que conversa ≠ o modelo que avalia.** Um LLM não consegue ser
caloroso, fluente E rigoroso ao mesmo tempo — ele escolhe um. O modelo de conversa
conversa; um **avaliador assíncrono** roda sobre a transcrição *depois* da sessão.
Contabilidade nunca em tempo real.

**(d) O Anki é a fonte de verdade do reconhecimento. O tutor é a fonte de verdade
da produção.** Esta é a divisão central do sistema:

| | Anki | Tutor |
|---|---|---|
| Mede | reconhecimento passivo | produção espontânea |
| Agenda | FSRS nativo do Anki | pauta de conversa |
| Dono do dado | `collection.anki2` | SQLite local |
| Escreve no outro | não | sim, com curadoria |

**Corolário: não implemente um segundo scheduler.** O Anki já roda FSRS com anos
de histórico calibrado. Rodar `py-fsrs` em paralelo cria dois cronogramas
concorrentes que divergem em semanas. O tutor **lê** o estado de agendamento do
Anki e **nunca** reescreve intervalos.

**(e) Toda sessão tem agenda e critério de saída**, derivados do que está vencendo
no Anki + os padrões de erro acumulados.

---

## 3. Restrição dura: custo zero

Tudo em free tier ou local. Sem cartão de crédito. Se algum componente não tiver
opção gratuita viável, **me avise antes de implementar**. Quando o free tier
estourar, degrade com elegância (fallback local), nunca quebre.

---

## 4. Stack

Verifique versões e disponibilidade atuais antes de fixar dependências.

| Camada | Escolha | Observações |
|---|---|---|
| Orquestração | **Pipecat** (`pipecat-ai`) | VAD, turn detection, barge-in, WebRTC. Não reinvente. |
| VAD | **Silero VAD** | Já integrado ao Pipecat. |
| STT | **Groq `whisper-large-v3-turbo`** | Free tier ~2.000 req/dia, ~7.200s áudio/hora. |
| STT fallback | **faster-whisper** local, modelo `medium` | |
| LLM conversacional | **Gemini free tier** (Flash) | Melhor alemão entre as gratuitas. Streaming. |
| LLM avaliador | **Groq** (`llama-3.3-70b-versatile` / `gpt-oss-120b`) | Assíncrono, latência irrelevante. |
| TTS | **edge-tts** | Grátis, sem API key. `de-DE-KatjaNeural`, `de-DE-ConradNeural`, `de-DE-AmalaNeural`, `de-DE-KillianNeural`. Rotacione, e inclua `de-AT` / `de-CH` ocasionalmente — treino de ouvido pra C1. |
| TTS fallback | **Piper TTS**, voz `de_DE-thorsten-high` | Offline. |
| Gramática | **LanguageTool** self-hosted | Sinal determinístico, independente do LLM. |
| **Anki** | **AnkiConnect** (`localhost:8765`) | Add-on de terceiros. Exige Anki desktop aberto. |
| Anki (leitura offline) | **`anki` pylib** sobre cópia de `collection.anki2` | Somente leitura, somente sobre cópia. Ver §5.4. |
| Banco | **SQLite** | Migrations versionadas. |
| Config | **pydantic-settings** + `.env` | Todo provider trocável por env var. |

**Removido da v1:** `py-fsrs`. O Anki já agenda.

---

## 5. Integração com o Anki

Esta seção é o núcleo da v2. Trate-a com o mesmo peso do pipeline de voz.

### 5.1 Descoberta antes de implementação

Meu deck foi construído ao longo de anos, o que significa que os note types são
quase certamente **inconsistentes**: nomes de campos diferentes, cards antigos com
formato diferente dos novos, cloze misturado com basic, HTML e referências de mídia
no meio dos campos.

Antes de escrever o ingestor, escreva um **script de inspeção** que reporte:

- decks e subdecks existentes, com contagem
- note types em uso e seus campos
- distribuição de tags
- amostra de 20 notes por note type
- quantos notes têm HTML, cloze, `[sound:...]`, imagens
- distribuição de estabilidade FSRS e contagem de leeches

**Me mostre esse relatório antes de propor o mapeamento.** O mapeamento
note type → modelo interno vai ser um arquivo de config (`anki_mapping.yaml`),
não código, porque vai precisar de ajuste manual.

### 5.2 Anki → Tutor (leitura)

Sincronize periodicamente para uma tabela espelho local. Puxe, por note:

- `note_id` (chave estrangeira estável — nunca copie o conteúdo como chave)
- campos mapeados: `form_de`, `gloss_pt`, `example_de`, `tags`
- estado de agendamento por card: `due`, `interval`, `stability`, `difficulty`,
  `reps`, `lapses`, `queue`, `type`
- flag de **leech**

Deriva daí três listas que alimentam o planner:

**Lista A — vencendo hoje.** Cards que o Anki vai me mostrar hoje ou mostrou
ontem. O tutor tenta elicitar essas palavras em conversa. Isso transforma revisão
passiva em produção ativa no mesmo ciclo — é o ganho mais direto da integração.

**Lista B — leeches.** Cards que eu erro repetidamente. Leech quase sempre
significa card sem contexto suficiente. Conversa fornece contexto. Priorize
altíssimo.

**Lista C — vocabulário morto.** *A query mais importante do sistema.* Cards com
alta estabilidade FSRS (reconhecimento consolidado) e **zero ou quase zero
produção espontânea registrada pelo tutor**. Isto é conhecimento passivo puro, e é
exatamente o gap B2→C1. Espere centenas de resultados no início. Esta lista deve
ter visibilidade de primeira classe: comando de CLI próprio, e deve encolher
mensuravelmente ao longo dos meses. **É a métrica-mestre do projeto.**

### 5.3 Tutor → Anki (escrita, com curadoria)

Escrita **só via AnkiConnect**, nunca direto no arquivo. Três operações:

**(1) Tagging.** Quando eu falho em produzir uma palavra que estava na pauta,
adicione a tag `tutor::nicht-produziert` no note. Quando eu produzo
espontaneamente, `tutor::produziert-YYYY-MM`. Tags são não-destrutivas e me deixam
filtrar no próprio Anki.

**(2) Enriquecimento de notes existentes.** Quando eu uso corretamente uma palavra
em conversa, adicione a **minha própria frase** como campo de exemplo extra
(`Tutor-Beispiel`). Exemplo autogerado por mim, num contexto que me interessa, é
memoravelmente superior a exemplo de dicionário.

**(3) Criação de cards novos — em subdeck separado.** Quando o avaliador detecta
uma lacuna lexical (circunlóquio, pausa longa, lusismo), gere um card contendo:
- a palavra/colocação alemã correta
- **a frase que eu estava tentando dizer**, com a lacuna marcada
- o contexto da conversa

Vá para `Deutsch::Tutor::Eingang`, com tag `tutor::neu`. **Nunca escreva no meu
deck principal automaticamente.** Comando de CLI `tutor anki review` me mostra os
pendentes e eu aprovo, edito ou rejeito antes de promover.

### 5.4 Failure modes e segurança

Meu deck é insubstituível. Trate cada operação de escrita com essa premissa.

- **AnkiConnect exige Anki desktop aberto.** Detecte ausência e degrade: a sessão
  roda normalmente com o último espelho sincronizado; escritas ficam numa fila
  (`pending_anki_writes`) e são drenadas quando o AnkiConnect voltar. Nunca falhe
  uma sessão por causa disso.
- **Nunca abra `collection.anki2` diretamente com o Anki rodando.** Risco real de
  corrupção por lock do SQLite. Se precisar de leitura offline, copie o arquivo
  primeiro e leia a cópia, em modo somente leitura.
- **Não existe API pública do AnkiWeb.** Todo caminho passa pelo desktop local.
  Não tente contornar.
- **Backup automático antes de qualquer batch de escrita.** Chame
  `exportPackage` via AnkiConnect e guarde com timestamp. Mantenha os últimos 10.
- **Dry-run obrigatório.** Toda operação de escrita tem `--dry-run` e ele é o
  default no CLI. Escrever de verdade exige flag explícita.
- **Idempotência.** Rodar a sincronização duas vezes não pode duplicar tags,
  exemplos ou cards. Chaveie por `note_id` + hash do conteúdo.

---

## 6. Schema do estado

**`anki_notes`** — espelho local, reconstruível, nunca fonte de verdade
- `note_id` (PK, id do Anki), `note_type`, `deck`, `tags`
- `form_de`, `gloss_pt`, `example_de` (mapeados via `anki_mapping.yaml`)
- `stability`, `difficulty`, `due`, `reps`, `lapses`, `is_leech`
- `synced_at`

**`production_state`** — o que o Anki não sabe. Uma linha por `note_id`.
- `note_id` (FK), `times_produced_spontaneously`, `times_produced_prompted`,
  `times_failed_to_produce`, `last_produced_at`, `first_produced_at`
- `production_level` (0–5, derivado)
- **Nunca escreva agendamento aqui.** Agendamento é do Anki.

**`error_log`**
- `id`, `session_id`, `category` (§7), `utterance_de`, `correction_de`,
  `severity` (`impede_compreensao` | `marca_estrangeiro` | `registro`),
  `source` (`languagetool` | `llm` | `both`), `related_note_id` (nullable), `created_at`

**`error_patterns`** — agregação materializada
- `category`, `count_30d`, `trend`, `last_targeted_at`

**`lexical_gaps`** — lacunas detectadas em conversa, antes de virarem card
- `id`, `session_id`, `attempted_utterance_de`, `target_word_de`, `context`,
  `status` (`pending` | `approved` | `rejected` | `pushed`), `anki_note_id` (nullable)

**`sessions`**
- `id`, `started_at`, `duration_s`, `topic`, `agenda` (JSON), `transcript_path`,
  `audio_path`, `outcome` (JSON)

**`fluency_metrics`** — por sessão
- `words_per_minute`, `mean_pause_ms`, `long_pause_count` (>1.5s),
  `filler_ratio`, `mean_turn_length_words`, `self_correction_count`
- Calculável de graça dos timestamps do VAD. Para B2→C1 estas métricas dizem mais
  sobre progresso do que contagem de erros.

**`pending_anki_writes`** — fila de escrita
- `id`, `op_type`, `payload` (JSON), `created_at`, `applied_at`, `error`

**`profile`**
- interesses, objetivos, nível estimado por habilidade

---

## 7. Taxonomia de erros — alemão B2→C1

Enum deliberadamente enviesado pro meu nível. **Não inclua categorias A1/A2** —
poluem o sinal.

**Precisão residual**
- `adjektivdeklination` — a maior armadilha de B2
- `genus` · `kasus_rektion` · `wechselpraeposition`
- `praepositionalverb` — `sich freuen auf/über`, `bestehen aus/auf`
- `verbstellung` — Verbklammer, Nebensatz encadeado
- `konjunktiv` — Konjunktiv II vs `würde`, Konjunktiv I em discurso indireto
- `genitiv`

**Naturalidade (o que separa B2 de C1)**
- `kollokation` — `eine Entscheidung machen` em vez de `treffen`
- `modalpartikel` — `doch`, `mal`, `ja`, `halt`, `eben`, `wohl`, `denn`.
  **Prioridade alta.** Marcador mais forte de soar nativo, e o mais negligenciado
  no ensino formal justamente por só se aprender em conversa.
- `konnektor` — `zumal`, `allerdings`, `dennoch`, `gleichwohl`, `insofern`
- `register` · `nominalstil` · `wortstellung_information` (Vorfeld, tema/rema)

**Fluência**
- `lexikalische_luecke` — pausa longa por falta de palavra → alimenta `lexical_gaps`
- `umschreibung` — circunlóquio onde existia palavra precisa → idem
- `lusismus` — interferência do português

---

## 8. O briefing de sessão

Montado dinamicamente pelo `planner`, a partir do Anki + padrões de erro:

1. **Agenda com critério de saída.** Exemplo real do formato esperado:
   *"Hoje: elicitar 9 itens vencendo no Anki (lista anexa); atacar 3 leeches;
   forçar produção de 4 itens da lista de vocabulário morto; corrigir
   `adjektivdeklination` (23 ocorrências em 30 dias). Encerre quando 6 dos 9 itens
   tiverem sido produzidos e 4 declinações saírem corretas sem apoio."*

2. **Elicitação, não teste.** O tutor **nunca** pergunta "como se diz X?". Ele
   conduz a conversa para territórios onde a palavra-alvo é a escolha natural, e
   espera. Se eu circunloquiar, ele registra a lacuna e segue — sem entregar a
   palavra na hora. Entrega no debrief final.

3. **Orçamento de correção.** Máximo 2 erros por turno. Prioridade: (1) impede
   compreensão, (2) categorias-alvo do dia, (3) resto — ignore.

4. **Recast durante, explícito no fim.** Durante: repete a frase corrigida
   naturalmente, sem meta-comentário, sem quebrar o fluxo. No fim: bloco de
   explicação dos padrões. Pedagogia estabelecida (recast + delayed explicit
   feedback); o modelo obedece bem quando instruído.

5. **Controle de dificuldade (i+1).** Faixa lexical, comprimento de frase e tempos
   verbais calibrados ~10-15% acima do nível estimado.

6. **Anti-bajulação.** Proibir `Sehr gut!`, `Toll!`, `Ausgezeichnet!` genéricos.
   Elogio só se específico e verificável. Nenhum elogio > elogio vazio.

7. **Persistência no papel.** Não muda de assunto quando eu desvio, não vira
   assistente-geral, não responde em português.

8. **Tópico ancorado nos meus interesses**, do `profile`.

### Ferramentas expostas ao tutor (function calling)

- `mark_item_produced(note_id, spontaneous: bool)`
- `mark_item_failed(note_id, what_i_said: str)`
- `log_error(category, utterance, correction, severity)`
- `log_lexical_gap(attempted_utterance, target_word, context)`
- `end_session(objectives_met: list, summary_de: str)`

---

## 9. Avaliador assíncrono

Ordem de execução, depois da sessão:

1. **LanguageTool.** Determinístico, sem alucinação. Erros mecânicos com alta
   precisão.
2. **LLM avaliador**, recebendo a saída do LanguageTool como contexto + a lista de
   itens-alvo da sessão. Cuida do que o LanguageTool não vê: colocação,
   Modalpartikeln, registro, naturalidade, lusismos, e **verificação de produção**
   (o item-alvo apareceu? espontâneo ou induzido?).
3. **Métricas de fluência** dos timestamps do VAD.
4. **Aplicação transacional** ao estado local.
5. **Enfileiramento das escritas do Anki** (tags, exemplos, cards novos como
   pendentes). Nada vai pro Anki sem passar pela fila.

Saída do LLM em **JSON estruturado validado com Pydantic**. Falhou validação →
retry com o erro no contexto. Falhou de novo → grava raw, sinaliza revisão manual.
**Nunca aplique parcialmente ao estado.**

---

## 10. Armadilha crítica: Whisper corrige gramática

**Risco número um do projeto.** Whisper é treinado pra produzir transcrição limpa e
normaliza erros do falante — vira `ich habe nach Hause gegangen` em
`ich bin nach Hause gegangen`. Pra um tutor, isso apaga o dado mais valioso que
existe.

Mitigações a implementar **e medir**:

- `initial_prompt` instruindo transcrição literal, com erros, hesitações e fillers
- `temperature=0`
- Guardar sempre o **áudio bruto**, não só a transcrição
- Word-level confidence: confiança baixa em região gramaticalmente suspeita é
  sinal de normalização
- **Teste de regressão obrigatório:** grave 20 frases minhas com erros deliberados
  e conhecidos, meça a taxa de preservação. Se < 70%, me avise. ~~A alternativa é
  mandar o áudio direto pro Gemini (aceita input de áudio nativo e não normaliza
  como o Whisper) na etapa de avaliação.~~ — **essa alternativa foi medida e
  reprovou. Não a siga. Ver §10.1.**

Documente o resultado no README. Não trate como detalhe.

### 10.1 Resultado do teste — executado em 2026-08-03/04

Baseline: `baselines/asr_error_preservation/2026-08-04.json`.
Invariantes que ele gerou: `ARCHITECTURE.md` §7.1 (I-1, I-2, I-3).

**O limiar foi cruzado.** Preservação em `A_morphologie`: **38%** (Groq turbo),
**50%** (Groq com `initial_prompt` literal + T0), **25%** (faster-whisper medium).
Os três abaixo de 70%. Sintaxe e léxico, em contraste, ficam em 100% com qualquer
engine — o problema é morfologia, não transcrição em geral.

**A saída de emergência proposta acima está REFUTADA.** Mandar o áudio direto pro
Gemini para ele apontar os erros, sem transcrever, foi medido como condição C5:
**14,3%** (3/21). Pior que qualquer Whisper, em todos os três grupos — inclusive
nos dois onde todo transcript barato acerta 100%. A premissa "não normaliza como o
Whisper" está errada: **o Gemini normaliza mais**, quando não é obrigado a
escrever o que ouviu.

Medido same-model (`gemini-3.5-flash-lite` dos dois lados, mesmo áudio, mesma
temperatura, mesmo dia):

| | A_morphologie | B_wortstellung | C_lexikalisch | geral |
|---|---|---|---|---|
| **C4** — transcreve, depois julga | 50% | 100% | 100% | **81,0%** |
| **C5** — julga direto do áudio | 12% | 14% | 17% | **14,3%** |

O que separa 81% de 14% não é o acesso ao áudio: é **a obrigação de emitir a
transcrição literal antes do veredito**. O transcript verbatim não é subproduto do
juízo — é o que torna o juízo possível.

**O caminho correto, portanto, não é escolher entre transcript e áudio.** É:

1. **Nenhum veredito sem transcrição verbatim no mesmo turno** (invariante I-1).
   Vale para o caminho batch e para a Live API.
2. **Morfologia nunca vira correção categórica com uma engine só** (I-2) — 50% é
   o teto do melhor caso medido, e 50% é cara ou coroa. Exige concordância entre
   duas engines; sem ela, o erro entra como baixa confiança e não é dito ao
   usuário.
3. **Divergência entre engines é preservada como sinal** (I-3), não suprimida.

Achado secundário, medido: morfologia depende também do **tamanho do modelo**, não
só do transcript. Mesmo prompt verbatim, mesmo áudio: `gemini-flash-latest` fez
75% em `A_morphologie`, `gemini-3.5-flash-lite` fez 50%; B e C ficaram em 100% nos
dois. O modelo barato resolve sintaxe e léxico; morfologia paga por modelo maior.

Esse 75% é o **único** resultado de engine única que passa dos 70% em morfologia —
e vem de um alias móvel (`-latest`), irreprodutível, o mesmo que estourou a cota
livre na 1ª rodada. Com modelo concreto, o melhor caso é 50%. I-2 existe porque o
único número que a dispensaria não é um número que se possa repetir.

---

## 11. Roadmap

**Fase 0 — Anki.** Script de inspeção (§5.1), relatório, `anki_mapping.yaml`,
ingestão para o espelho local, e as três listas (A, B, C) consultáveis por CLI.
**Nada de voz ainda.** Critério de sucesso: `tutor anki dead-vocab` me devolve uma
lista de palavras que eu reconheço e nunca uso, e eu olho e concordo.

**Fase 1 — Loop de voz fechado.** Planner, pipeline Pipecat fim a fim em alemão,
transcrição salva, avaliador escrevendo no estado local. CLI. **Sem UI, sem
escrita no Anki ainda.** Critério: rodar duas sessões e ver a segunda começar
sabendo o que aconteceu na primeira.

**Fase 2 — Escrita no Anki + pedagogia.** Fila de escrita, dry-run, backup,
`tutor anki review`. Taxonomia completa, LanguageTool, métricas de fluência,
agenda automática.

**Fase 3 — Latência.** Alvo <1,2s voice-to-voice. Barge-in confiável. Fallback
automático entre providers.

**Fase 4 — Visibilidade.** Dashboard local: curva de vocabulário morto ao longo do
tempo (métrica-mestre), fluência, mapa de calor de erros.

Não pule fases. Não construa UI antes da Fase 4.

---

## 12. O que NÃO fazer

- **Não implemente um segundo scheduler SRS.** O Anki agenda. Ponto.
- **Não escreva direto em `collection.anki2`.** Só AnkiConnect.
- **Não escreva no meu deck principal automaticamente.** Subdeck + tag + aprovação.
- Não use conteúdo de card como chave — use `note_id`.
- Não use RAG sobre transcrições como memória primária
- Não peça avaliação em tempo real ao modelo conversacional
- Não escreva persona genérica ("professor amigável e paciente")
- Não hardcode provider fora da config
- Não implemente scoring de pronúncia — não há opção gratuita decente e LLM não
  julga sotaque. Fora de escopo, documente.
- Não colapse reconhecimento e produção numa métrica só
- Não invente rate limits; consulte a documentação atual

---

## 13. Entregável desta primeira interação

**Não escreva código de produção ainda.** Me devolva:

1. Estrutura de diretórios proposta
2. **O script de inspeção do Anki (§5.1) — este pode ser escrito e rodado já**,
   porque o resto depende do que ele encontrar
3. Schema completo em DDL, com justificativa das decisões não óbvias
4. As interfaces abstratas de STT / LLM / TTS / AnkiClient
5. As três queries (listas A, B, C) em SQL, especialmente a de vocabulário morto —
   incluindo como você define "alta estabilidade" e o limiar de produção
6. Exemplo real e completo do system prompt montado (em alemão, como será enviado
   ao modelo), para um aluno fictício com 3 padrões de erro, 9 itens vencendo no
   Anki e 4 itens de vocabulário morto
7. Schema Pydantic da saída do avaliador
8. Riscos técnicos que você identificou e que eu não mencionei
9. Qualquer ponto deste spec com o qual você discorde, e por quê

Depois que eu aprovar, implementamos a Fase 0.

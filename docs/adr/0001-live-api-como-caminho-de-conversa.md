# ADR 0001 — A conversa vai pela Live API do Gemini

- **Data:** 2026-08-04
- **Status:** aceita (decisão de Bruno, bloco F1.0 da Fase 1)
- **Contexto normativo:** `ARCHITECTURE.md` §7.1 (I-1/I-2/I-3) e §7.2 (D-1 a D-4)
- **Evidência:** `docs/spike-2026-08-04-pipecat-live-api.md`,
  `baselines/asr_error_preservation/2026-08-04.json`

## Decisão

A **conversa** da sessão roda na **Live API do Gemini**
(`GeminiLiveLLMService` do Pipecat 1.7), com Silero VAD local no transporte.

A **avaliação** continua batch, depois da sessão, sobre o áudio bruto, com **duas
engines**: Groq `whisper-large-v3-turbo` na configuração C2 (`initial_prompt`
literal + `temperature=0`) e Gemini Flash Lite em modo verbatim (C4).

A alternativa descartada era montar a conversa como pipeline STT→LLM→TTS com o
LLM conversacional no mesmo Flash Lite do avaliador.

## Por que — o argumento é de cota, e é aritmético

A D-3 põe o **Gemini verbatim como uma das duas engines obrigatórias** do
avaliador. Não é escolha: I-2 exige concordância entre duas engines para
morfologia, e a segunda engine que temos de graça é o Flash Lite. O avaliador,
portanto, **vive dos 500 RPD** do Flash Lite.

Os dois desenhos consomem cota de formas incompatíveis:

| | conversa na Live API | conversa no Flash Lite |
|---|---|---|
| conversa | requests **ilimitados** (só TPM capado) | consome os 500 RPD |
| avaliação | 500 RPD **inteiros** | disputa os mesmos 500 RPD |
| quem falta primeiro | ninguém | a avaliação |

Pondo a conversa no Flash Lite, sessão e avaliação competem pelo mesmo balde — e
a que não pode faltar é a **avaliação**. Uma sessão que degrada é uma sessão
ruim; uma avaliação que não roda é uma sessão **perdida**, porque o áudio bruto
já foi gravado e o dado pedagógico nunca entra no estado. A assimetria de dano
decide.

## A ressalva R1 já estava neutralizada antes deste argumento

A R1 do spike diz que o transcript da Live API não é verbatim e **não há onde
pedir "preserve o erro"** (`AudioTranscriptionConfig()` é construído sem
argumento e não é exposto em `GeminiLiveLLMSettings`).

Isso seria fatal se o transcript da Live fosse insumo de veredito. **Não é** — a
D-2 já o rebaixou a índice em tempo real: produção de lema, rastreio de tópico,
contagem de palavras. Para essas três coisas, normalizar é **inofensivo**. O que
a normalização destrói é preservação de erro, e preservação de erro é trabalho do
batch sobre o áudio bruto, medido em 81,0% (C4) contra 14,3% (C5).

Ou seja: a R1 não é custo desta decisão. Ela já tinha sido paga pela D-2.

## Consequência de desenho — providers atrás de interface

Esta decisão **não pode virar acoplamento**. O §4 do `ARCHITECTURE.md` já põe
STT/LLM/TTS atrás de `Protocol`s resolvidos por nome a partir do `.env`; o
caminho de conversa segue a mesma regra.

O loop de voz é escrito contra uma interface **`ConversationBackend`** com duas
implementações previstas:

1. `LiveApiBackend` — Live API do Gemini (a única que existe hoje);
2. `AssembledBackend` — pipeline STT→LLM→TTS montado (prevista, não escrita).

Trocar de uma para a outra tem que ser **config, não refactor**. A assimetria de
sempre: fixo → flexível é reversível e barato; flexível → fixo é impossível.

## O modelo fixado

`GEMINI_MODEL_LIVE=models/gemini-3.1-flash-live-preview` (Bruno, 2026-08-04).

Escolhido entre os que a chave enxerga com `bidiGenerateContent`, excluídos o
alias `-latest`, o `live-translate` e o `robotics-er-streaming`. Fica na geração
3.x, coerente com o `gemini-3.5-flash-lite` do avaliador.

Duas ressalvas registradas para não serem redescobertas:

1. **`preview` no id.** Modelo de preview pode sumir sem aviso. Quando sumir, o
   sintoma será erro de conexão na abertura da sessão, não degradação — e a
   resposta é trocar o id no `.env`, **nunca** apontar para um alias.
2. **Não expõe `countTokens`** (só `bidiGenerateContent`), ao contrário dos
   `2.5-flash-native-audio`. Como a Live API é capada por TPM e não por RPD, não
   dá para pré-contar tokens contra o teto: o limite se descobre batendo nele. É
   aceitável porque a cota que precisava de proteção é a do avaliador, e essa
   está em outro balde — que é o argumento inteiro desta ADR.

## O que esta decisão NÃO autoriza

- Não autoriza veredito no caminho ao vivo. I-1 continua valendo para a Live API:
  o tutor ao vivo conversa, não julga.
- Não autoriza dispensar o áudio bruto (D-1). Falha ao gravar aborta a sessão.
- Não autoriza dispensar o Silero VAD local (D-4): a Live não emite
  `UserStartedSpeakingFrame`/`UserStoppedSpeakingFrame`, e sem eles
  `fluency_metrics` fica vazia para sempre.
- Não autoriza alias de modelo. `GEMINI_MODEL_LIVE` é id concreto no `.env`, pelo
  mesmo motivo que derrubou o 75% irreprodutível do C4 no baseline.

## Como reverter

Escrever `AssembledBackend` e apontar `conversation_backend` no `.env`. Nenhuma
tabela, nenhum invariante e nenhum contrato Pydantic muda: a fronteira da
interface foi desenhada para que a reversão custe uma implementação, não uma
migração.

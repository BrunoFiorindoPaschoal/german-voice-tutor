# Spike — Pipecat 1.7 e a Live API do Gemini (2026-08-04)

> **Status: lido e aceito em 2026-08-04.** O encaminhamento sugerido no fim deste
> documento virou decisão em `ARCHITECTURE.md` **§7.2** (D-1 a D-4). Este arquivo
> continua sendo o **registro da evidência**, não a decisão — se você quer saber o
> que vale, leia o §7.2; se quer saber por que, leia aqui.

**Spike timeboxed. Nada aqui é código de produção.** Duas
perguntas, respondidas contra o código real do `pipecat_ai-1.7.0-py3-none-any.whl`
(baixado do PyPI, extraído e executado offline). Números de linha são desse wheel.

## Pergunta 1 — o Pipecat 1.7 suporta a Live API do Gemini nativamente?

**Sim.** Serviço de primeira classe, não integração de terceiro.

- `pipecat/services/google/gemini_live/llm.py` — 2 139 linhas.
- Classe `GeminiLiveLLMService(LLMService[GeminiLiveLLMAdapter])` (linha 401),
  com `session_resumption`, context window compression, `thinking`,
  `enable_affective_dialog`, `proactivity`, VAD do servidor (`GeminiVADParams`),
  function calling e Files API (`gemini_live/file_api.py`).
- Variante Vertex em `gemini_live/vertex/llm.py`.

Atenção ao renomear: em versões antigas o módulo era `gemini_multimodal_live`.
Em 1.7 é `gemini_live`. Tutorial velho não vai importar.

Nota de API: passar `model=` no construtor já emite `DeprecationWarning` — a
forma corrente é `settings=GeminiLiveLLMService.Settings(model=...)`.

## Pergunta 2 — dá pra capturar o transcript de ENTRADA em paralelo?

**Sim, e ele vem ligado por padrão.** Não há o que negociar com o fluxo de áudio:
são ramos separados da mesma mensagem do servidor.

**Evidência, três pontos no código:**

1. `llm.py:1151` — o `LiveConnectConfig` pede transcrição de entrada
   **hardcoded**, em toda sessão:

   ```python
   input_audio_transcription=AudioTranscriptionConfig(),
   output_audio_transcription=AudioTranscriptionConfig(),
   ```

2. `llm.py:1315-1319` — o dispatch trata áudio e transcript como ramos
   independentes do `server_content`. O transcript não intercepta o áudio:

   ```python
   if sc and sc.model_turn:            # <- caminho do ÁUDIO
       await self._handle_msg_model_turn(message)
   if sc and sc.input_transcription:   # <- caminho do TRANSCRIPT DE ENTRADA
       await self._handle_msg_input_transcription(message)
   if sc and sc.output_transcription:  # <- transcript da fala do BOT
       await self._handle_msg_output_transcription(message)
   ```

3. `llm.py:1904-1911` — o transcript do usuário sai como `TranscriptionFrame`
   empurrado **UPSTREAM**, direção oposta à do áudio do bot:

   ```python
   await self.push_frame(
       TranscriptionFrame(text=text, user_id="", timestamp=time_now_iso8601(),
                          result=result),
       FrameDirection.UPSTREAM,
   )
   ```

**Prova executável (offline, sem rede, sem consumir cota).** Alimentando o
handler com uma `server_content` que só tem `input_transcription` e grampeando
`push_frame`:

```
frames capturados: [('TranscriptionFrame', 'UPSTREAM', 'Ich habe ein neuen Sensor bestellt.')]
PROVADO: transcript de entrada disponível como TranscriptionFrame UPSTREAM
```

Capturar é um `FrameProcessor` passivo colocado entre a entrada e o LLM, que
filtra por tipo **e direção** e reencaminha sempre:

```python
class UserTranscriptTap(FrameProcessor):
    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.UPSTREAM:
            self.utterances.append({"text": frame.text, "timestamp": frame.timestamp,
                                    "raw": frame.result})
        await self.push_frame(frame, direction)   # sem isto o pipeline trava
```

O filtro de direção não é zelo: o transcript da fala do **bot** é a mesma
informação vindo DOWNSTREAM como `TTSTextFrame`. Sem filtrar, o avaliador
pontuaria a fala do tutor como se fosse a do aluno.

`frame.result` carrega o `LiveServerMessage` cru — guarde-o, é o único lugar com
o que o servidor de fato mandou.

## As três ressalvas que mudam o desenho da Fase 1

### R1 — o transcript da Live API não é verbatim, e não há botão para torná-lo

`AudioTranscriptionConfig()` é construído **sem argumento nenhum** e não é
exposto em `GeminiLiveLLMSettings`. Os campos que existiriam ficam todos vazios:
`language_codes`, `custom_vocabulary`, `word_timestamp`, `diarization`. E não há
campo de instrução: **não existe onde pedir "preserve o erro"**.

Ou seja: é o ASR normalizador do Google, exatamente o modo de falha que o teste
§10 mediu. Pela invariante **I-1**, esse transcript sozinho **não pode fundamentar
veredito**; pela **I-2**, não chega nem perto de sustentar correção de morfologia.

Para o que ele serve, e serve bem: verificação de produção (o lema-alvo apareceu?),
rastreio de tópico, contagem de palavras, índice em tempo real da sessão.

### R2 — não há `UserStartedSpeakingFrame` / `UserStoppedSpeakingFrame`

> **Promovida de ressalva a requisito** (§7.2, D-4): Silero VAD local é condição
> de saída da Fase 1, e `VadSettings` tem duas mudanças pendentes apontadas lá.

Está na própria docstring da classe (`llm.py:405-418`): a Live API expõe
`interrupted`, mas nenhum sinal confiável de início/fim de turno. Consequência
direta e não óbvia: **`FluencyMetrics` do `ARCHITECTURE.md` §7 não é computável**
com o setup padrão — `mean_pause_ms`, `long_pause_count`,
`mean_turn_length_words` e `self_correction_count` saem todos dos timestamps de
VAD que esses frames carregam.

Saída: **Silero VAD local** (`pipecat/audio/vad/silero.py`) no transporte, que é
onde o `VadSettings` de `config.py` já vive. A própria docstring aponta o exemplo
`examples/realtime/realtime-gemini-live-locally-driven-turns.py`, com a ressalva
de que o turno local é heurística e pode não bater com o turno do servidor.

Isto não é opcional: sem VAD local, a Fase 1 entrega conversa mas não entrega
métrica de fluência.

### R3 — o transcript chega remontado, não palavra a palavra

`_handle_msg_input_transcription` (llm.py:1938) acumula os fragmentos em buffer e
corta por `match_endofsentence`, com flush por timeout de 0,5 s se não vier
pontuação. Você recebe frases, não tokens, e sem timing por palavra. Suficiente
para avaliação de texto; inútil para alinhar erro com região de áudio.

## O que isso implica — ✅ ADOTADO em ARCHITECTURE.md §7.2

A Live API **mantém** o valor: o transcript existe, é capturável e sai de graça
junto com a sessão. Mas é **um** transcript, do Google, normalizador. A I-2 exige
concordância entre duas engines, e a I-1 exige transcrição verbatim antes do
veredito — nenhuma das duas é satisfeita pelo caminho ao vivo sozinho.

Encaminhamento sugerido — **aceito, virou D-1/D-2/D-3/D-4 no §7.2**:

- Gravar o **áudio bruto do usuário** durante a sessão ao vivo, sempre.
  `AudioBufferProcessor` com `on_track_audio_data` dá a faixa do usuário separada
  da do bot e **não** depende dos frames de turno que faltam (R2) — só o
  `on_user_turn_audio_data` depende.
- O transcript da Live API vira índice barato em tempo real (produção, tópico,
  WPM), nunca insumo de veredito.
- A avaliação continua **batch, depois da sessão**, sobre o áudio bruto, com duas
  engines (Groq + Gemini verbatim), satisfazendo I-1/I-2/I-3.

## Como reproduzir este spike

```powershell
pip download "pipecat-ai==1.7.0" --no-deps --only-binary=:all: -d .
# extrair o .whl (é um zip) e ler pipecat/services/google/gemini_live/llm.py
```

O exemplo mínimo e a prova offline ficaram no scratchpad da sessão, fora do repo,
porque são spike e não código de produção.

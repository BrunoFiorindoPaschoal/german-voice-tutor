"""`ConversationBackend` sobre a Live API do Gemini. Ver `docs/adr/0001`.

Tudo aqui foi conferido contra o `pipecat-ai==1.7.0` **instalado no venv**, não
contra memória nem tutorial. Os fatos que sustentam o desenho, com a linha:

- `VADProcessor` emite `VADUserStartedSpeakingFrame`/`VADUserStoppedSpeakingFrame`
  a partir do áudio, **independentemente do serviço LLM**
  (`processors/audio/vad_processor.py:69-83`). É isto que torna D-4 possível
  apesar de `GeminiLiveLLMService` não emitir frame de turno
  (`gemini_live/llm.py:408-418`).
- O transcript do usuário sai como `TranscriptionFrame` **UPSTREAM**
  (`gemini_live/llm.py:1902-1911`); o do bot vem DOWNSTREAM como `TTSTextFrame`
  (`llm.py:2032-2040`). Daí o filtro de direção em `processors.py`.
- `settings=GeminiLiveLLMService.Settings(model=...)` é a forma corrente
  (`llm.py:536-538`).
- `on_track_audio_data` dispara por tamanho de buffer
  (`audio_buffer_processor.py:300-305`), **não** por frame de turno — ao
  contrário de `on_user_turn_audio_data` (`:360`), que nunca dispararia aqui.
  É a razão de D-1 ter escolhido um e não o outro.
- `PipelineTask`/`PipelineRunner` estão deprecados → `PipelineWorker`/`WorkerRunner`.

### Por que NÃO há edge-tts nem Piper neste backend

O F1.3 pedia TTS `edge-tts` (de-DE/de-AT/de-CH) com fallback Piper. **Não se
aplica a este caminho, e verificado no wheel:** `GeminiLiveLLMSettings.modalities`
tem default `AUDIO` (`llm.py:373-398`, `GeminiModalities` em `llm.py:253-261`) —
o modelo é native-audio e **gera a fala ele mesmo**. Encaixar um TTS aqui exigiria
trocar a modalidade para TEXT e sintetizar depois, jogando fora a voz nativa e
somando latência, para produzir o mesmo áudio duas vezes.

Consequência que o Bruno precisa saber, e que é uma perda real: a rotação de
dialeto **de-AT/de-CH não existe** neste caminho. O mapa de idiomas do serviço só
tem `Language.DE` e `Language.DE_DE`, ambos para `"de-DE"` (`llm.py:179-180`);
`DE_AT`/`DE_CH` cairiam no fallback com aviso. `voice` são nomes de voz do Gemini
(`Charon`, …), não variantes regionais.

edge-tts e Piper continuam sendo a escolha certa para o `AssembledBackend`, a
segunda implementação prevista da interface — que é exatamente para isso que a
interface existe.
"""

from __future__ import annotations

import asyncio
import contextlib
import pathlib
import time
import wave

import tutor.compat  # noqa: F401  — DEVE vir antes do Pipecat. Ver o módulo.
from loguru import logger
from pipecat.audio.resamplers.soxr_stream_resampler import SOXRStreamAudioResampler
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import Frame, InputAudioRawFrame, LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.processors.audio.vad_processor import VADProcessor
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService, GeminiVADParams
from google.genai.types import EndSensitivity
from pipecat.transports.local.audio import LocalAudioTransportParams
from pipecat.workers.runner import WorkerRunner

from tutor.config import VadSettings, get_settings
from tutor.session import parada
from tutor.voice import devices, ferramentas
from tutor.voice.bargein import (
    AudioRecebidoTap,
    AudioReproduzidoTap,
    ContagemDeAudio,
)
from tutor.voice.interfaces import (
    BackendConfig,
    ConversationBackend,
    ConversationRecord,
    LatencyRun,
    RecordingFailure,
)
from tutor.voice.keepalive import KeepAliveMixer
from tutor.voice.latency import (
    PONTO_DISPOSITIVO,
    PONTO_SERVIDOR,
    PONTO_VAD,
    LatencyRecorder,
    LatencyTap,
    commit_curto,
)
from tutor.voice.processors import (
    EstadoDaVoz,
    TranscriptCollector,
    UserTranscriptTap,
    VadSegmentTap,
    VozTap,
)
from tutor.voice.stereo import montar_transporte

#: Taxa em que tudo roda depois do resampler. 16 kHz porque é o que o Silero
#: aceita (`audio/vad/silero.py:175-186`) e é a variante `16k` do baseline §10 —
#: os 81,0% do C4 e os 50% em morfologia foram medidos exatamente nela.
PIPELINE_SAMPLE_RATE = 16000

#: F5.3.2 — a decisão que o enunciado mandou trazer como OPÇÃO COM CUSTO, e
#: não tomar. Ela está aqui em vez de num `.env` de propósito: mudar isto muda
#: o que a sessão faz, e teria de subir a versão de formato (bloco 2).
#:
#: `True`  — o pipeline encerra a sessão no primeiro ErrorFrame não fatal.
#:           **Custo:** mata uma sessão que ia se recuperar. O serviço reconecta
#:           sozinho e só chama `push_error` depois de 3 falhas CONSECUTIVAS,
#:           mas ErrorFrame não fatal não vem só daí — qualquer processador
#:           pode empurrar um, e nem todos são terminais.
#: `False` — a sessão continua. **Custo:** ela pode seguir 20 min com o
#:           websocket morto e o Bruno falando sozinho.
#:
#: Hoje é `False`, e a razão é que o custo mudou: o erro agora é CONTADO, sai
#: em `logger.error` na tela e fica em `sessions.primeiro_erro_nao_fatal`. Uma
#: sessão perdida por engano é irrecuperável; uma sessão que morreu em silêncio
#: e agora grita é diagnosticável. **A escolha é do Bruno** — trocar para
#: `True` é uma linha, e não há dado nenhum sobre a frequência disto: o item H
#: nunca foi observado, porque nunca foi observável.
ENCERRAR_EM_ERRO_NAO_FATAL = False

#: ~1 s de áudio a 16 kHz mono int16. Com `buffer_size > 0` o
#: `on_track_audio_data` dispara periodicamente e o WAV cresce **durante** a
#: sessão. Com 0 ele só dispararia no `stop_recording`, e um crash no minuto 40
#: levaria os 40 minutos junto — o oposto do que D-1 pede.
def thinking_da_live() -> dict:
    """`GEMINI_LIVE_THINKING` vira `thinking_config`; vazio não muda nada."""
    nivel = get_settings().gemini_live_thinking.strip()
    from google.genai.types import ThinkingConfig
    return ThinkingConfig(thinking_level=nivel.upper()) if nivel else {}


AUDIO_FLUSH_BYTES = PIPELINE_SAMPLE_RATE * 2

#: Sintomas de cota estourada. A Live API não expõe `countTokens`, então o teto
#: de TPM só se descobre batendo nele: é condição **esperada**, não crash.
_SINAIS_DE_COTA = ("resource_exhausted", "quota", "429", "rate limit",
                   "resource has been exhausted")


class QuotaExceeded(RuntimeError):
    """Cota (TPM) estourada. Sessão encerrada limpa, áudio preservado."""


class InputResampler(FrameProcessor):
    """Reamostra o áudio de entrada para 16 kHz com `soxr`, antes do VAD.

    Existe por um fato medido, não por precaução: o `LocalAudioInputTransport`
    abre o PyAudio na taxa pedida e **não reamostra**
    (`transports/local/audio.py:78-90`), e o `SileroVADAnalyzer` levanta
    `ValueError` para qualquer taxa que não seja 8 k ou 16 k
    (`audio/vad/silero.py:175-186`). Sob WASAPI o microfone só abre a 48 kHz.
    Sem este processor, D-4 é impossível nesta máquina.

    Fica **antes** do `VADProcessor` e do serviço da Live: assim o VAD, o Gemini
    e o `AudioBufferProcessor` veem todos a mesma taxa, e não há um segundo lugar
    onde ela possa divergir.
    """

    def __init__(self, *, out_rate: int = PIPELINE_SAMPLE_RATE, **kwargs):
        super().__init__(**kwargs)
        self._out_rate = out_rate
        self._resampler = SOXRStreamAudioResampler()

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        if isinstance(frame, InputAudioRawFrame) and frame.sample_rate != self._out_rate:
            audio = await self._resampler.resample(
                frame.audio, frame.sample_rate, self._out_rate
            )
            frame = InputAudioRawFrame(
                audio=audio, sample_rate=self._out_rate, num_channels=1
            )

        await self.push_frame(frame, direction)


class _WavWriter:
    """Escreve o áudio bruto em disco **durante** a sessão.

    D-1 diz que falha ao gravar é falha da sessão. Este objeto é onde essa falha
    aparece: qualquer erro de escrita fica em `self.error` e o backend o converte
    em `RecordingFailure` — em vez de virar um `logger.warning` que ninguém lê e
    uma sessão de 40 minutos sem áudio.
    """

    def __init__(self, path: pathlib.Path, sample_rate: int):
        self.path = path
        self.bytes_written = 0
        self.error: BaseException | None = None
        self._fh = None
        self._wav = None
        try:
            # Abrimos o arquivo nós mesmos, e só então entregamos ao `wave`.
            # Com `wave.open(str(path))` um caminho inválido deixa um
            # `Wave_write` meio construído para o GC, e o `__del__` dele estoura
            # um `AttributeError: '_file'` no stderr muito depois — ruído que
            # aparece longe da causa.
            self._fh = open(path, "wb")
            self._wav = wave.open(self._fh, "wb")
            self._wav.setnchannels(1)
            self._wav.setsampwidth(2)
            self._wav.setframerate(sample_rate)
        except BaseException as exc:  # noqa: BLE001
            self._wav = None
            self.error = exc
            if self._fh is not None:
                with contextlib.suppress(BaseException):
                    self._fh.close()
                self._fh = None

    def write(self, data: bytes) -> None:
        if self.error is not None or self._wav is None or not data:
            return
        try:
            self._wav.writeframes(data)
            self.bytes_written += len(data)
        except BaseException as exc:  # noqa: BLE001 — é para capturar tudo mesmo
            self.error = exc

    def close(self) -> None:
        """Fecha o WAV. Sem isto o cabeçalho fica com tamanho zero e o arquivo
        é ilegível — é o que aconteceria num Ctrl+C sem tratamento."""
        if self._wav is not None:
            with contextlib.suppress(BaseException):
                self._wav.close()   # escreve o cabeçalho; não fecha o `_fh`
            self._wav = None
        if self._fh is not None:
            with contextlib.suppress(BaseException):
                self._fh.close()
            self._fh = None


def _e_cota(exc: BaseException) -> bool:
    texto = f"{type(exc).__name__} {exc}".lower()
    return any(s in texto for s in _SINAIS_DE_COTA)


class LiveApiBackend(ConversationBackend):
    """Conversa pela Live API do Gemini, com VAD local e gravação do áudio bruto.

    O que este backend **não** faz, e é deliberado: não julga nada. O transcript
    que ele coleta é índice (D-2); o veredito é do avaliador batch (D-3), sobre
    o áudio que ele gravou.
    """

    name = "gemini_live"

    def __init__(
        self,
        *,
        api_key: str,
        vad: VadSettings,
        input_device_name: str,
        output_device_name: str | None = None,
        output_channels: int = 2,
        output_host_api: str = "",
    ):
        # A chave circula como string e nunca é impressa, logada nem incluída em
        # mensagem de erro. Nada aqui valida o formato dela: `AQ.` é válido, o
        # legado `AIza` também, e quem decide é a API.
        self._api_key = api_key
        self._vad = vad
        self._input_device_name = input_device_name
        self._output_device_name = output_device_name
        self._output_channels = output_channels
        self._output_host_api = output_host_api

    async def healthy(self) -> bool:
        """Só responde pelo que dá para checar sem gastar cota: o microfone."""
        try:
            devices.resolve(self._input_device_name, entrada=True)
        except devices.DeviceNotFound:
            return False
        return True

    def _vad_params(self) -> VADParams:
        """`VadSettings` → `VADParams`. Os quatro campos casam 1:1.

        `inter_turn_silence_ms` **não** entra aqui de propósito: ele é medido
        depois, sobre os timestamps do VAD, e `stop_secs` é fim de turno. O
        F2.6 mediu a consequência disso: o piso dos intervalos entre segmentos
        é exatamente `stop_secs`, então a métrica é silêncio ENTRE TURNOS e
        nunca foi hesitação intra-turno — que é Fase 3.
        """
        return VADParams(
            confidence=self._vad.confidence,
            start_secs=self._vad.start_secs,
            stop_secs=self._vad.stop_secs,
            min_volume=self._vad.min_volume,
        )

    def _gemini_vad_params(self) -> GeminiVADParams | None:
        """Quem fecha o turno de verdade (F3.1). `_vad_params` acima é só o
        Silero LOCAL, observador — nunca decide fim de turno.

        `server_end_sensitivity="padrao"` devolve `None`, que é o
        comportamento de sempre (Gemini decide com a sensibilidade default
        dele, sem `automatic_activity_detection` na chamada).
        """
        sens = {
            "low": EndSensitivity.END_SENSITIVITY_LOW,
            "high": EndSensitivity.END_SENSITIVITY_HIGH,
        }.get(self._vad.server_end_sensitivity)
        if sens is None and self._vad.server_silence_duration_ms is None:
            return None
        return GeminiVADParams(
            end_sensitivity=sens,
            silence_duration_ms=self._vad.server_silence_duration_ms,
        )

    async def converse(self, config: BackendConfig) -> ConversationRecord:
        config.session_dir.mkdir(parents=True, exist_ok=True)
        user_audio_path = config.session_dir / "user_raw.wav"
        bot_audio_path = config.session_dir / "bot_raw.wav"

        mic = devices.resolve(self._input_device_name, entrada=True)
        spk = None
        params = LocalAudioTransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_in_sample_rate=mic.sample_rate,
            audio_in_channels=1,
            input_device_index=mic.index,
        )
        if self._output_device_name:
            spk = devices.resolve(
                self._output_device_name, entrada=False,
                canais=self._output_channels, host_api=self._output_host_api,
            )
            # `PREFERENCIA_HOST_API_OUT` decide qual host API sai daqui, e ela
            # é uma lista SEPARADA da entrada (C-F3-6). O host API resolvido
            # vai para `latency_runs`: sob MME e sob WASAPI são duas medições,
            # e sem a coluna elas seriam comparadas como se fossem uma.
            #
            # F3.3: e a contagem de canais vai junto, pela mesma razão. WASAPI
            # mono e WASAPI estéreo não são a mesma medição — são +25,6 dB e
            # −72,2 dB de THD+N. `checar_saida` recusa a primeira ANTES de
            # conectar, porque o PortAudio não a recusa nunca.
            devices.checar_saida(spk, self._output_channels)
            params.output_device_index = spk.index
            params.audio_out_channels = self._output_channels
            # O `BaseOutputTransport` reamostra o áudio do Gemini para esta taxa
            # (`base_output.py:589-597`), então pedir a taxa NATIVA do fone é o
            # que evita o `-9997` do WASAPI em modo compartilhado.
            params.audio_out_sample_rate = spk.sample_rate
            # Contra a primeira sílaba cortada em fone Bluetooth. Ver
            # `keepalive.py`: o mixer não mistura nada, ele só faz o transporte
            # usar o laço que gera silêncio em vez do que espera por frame.
            params.audio_out_mixer = KeepAliveMixer()

        # F3.3: estéreo é o transporte com `SaidaEstereo`, mono é o de fábrica.
        # A duplicação de canal acontece só no `write_audio_frame`; o pipeline
        # inteiro continua mono. Ver `tutor/voice/stereo.py` para os três fatos
        # do wheel que tornam qualquer ponto anterior errado.
        transport = montar_transporte(params)
        resampler = InputResampler(out_rate=PIPELINE_SAMPLE_RATE)
        vad_processor = VADProcessor(
            vad_analyzer=SileroVADAnalyzer(
                sample_rate=self._vad.sample_rate, params=self._vad_params()
            )
        )
        vad_tap = VadSegmentTap()
        # Redesign da GUI, Fase 2: o estado da voz para a tela. Duas pontas,
        # um estado — ver `EstadoDaVoz` para o porquê de não ser uma só.
        voz = EstadoDaVoz(config.canal)
        voz_vad, voz_saida = VozTap(voz, "vad"), VozTap(voz, "saida")
        # F3.1. Um coletor, três taps — os instantes passam em lugares
        # diferentes do pipeline e um `FrameProcessor` só ocupa um.
        lat = LatencyRecorder()
        lat_vad = LatencyTap(lat, PONTO_VAD)
        lat_servidor = LatencyTap(lat, PONTO_SERVIDOR)
        lat_saida = LatencyTap(lat, PONTO_DISPOSITIVO)
        transcripts = TranscriptCollector(legenda=config.legenda,
                                          canal=config.canal,
                                          legenda_ligada=config.legenda_ligada,
                                          sinais=config.sinais)
        user_tap = UserTranscriptTap(transcripts)   # antes da Live: fala do aluno
        # v10.2: a nota do debriefing da missão (`config.nota_apos_tutora`) entra
        # pelo mesmo injetor do sandbox, entre o agregador e o serviço.
        from tutor.voice.texto_backend import InjetorDeTurno  # import circular no topo
        injetor = InjetorDeTurno()
        if config.nota_apos_tutora is not None:
            def _apos_tutora() -> None:
                nota = config.nota_apos_tutora(transcripts.turns())
                if nota:
                    asyncio.get_running_loop().create_task(injetor.injetar(nota))
            transcripts.apos_tutora = _apos_tutora
        # F3.4 (C-F3-7). O relógio do corte: quanto áudio da tutora chegou e
        # quanto de fato saiu no fone. Os dois taps ficam em lados opostos do
        # `transport.output()`, e é essa distância que mede a interrupção.
        contagem = ContagemDeAudio()
        audio_recebido = AudioRecebidoTap(contagem)
        bot_tap = UserTranscriptTap(transcripts, contagem)  # fala do tutor
        # F6.18: ele ganhou o canal porque é ele quem sabe o que TOCOU — é dali
        # que a legenda sai sincronizada com o som, e é ali que o `bargein`
        # ganhou o emissor que nunca teve.
        audio_reproduzido = AudioReproduzidoTap(contagem, transcripts,
                                                canal=config.canal)

        encerrada = asyncio.Event()
        # F5.3.1: `ended_by` continua nascendo `interrupt`, mas agora ele é
        # SOBRESCRITO pelo handler `on_pipeline_finished` quando o pipeline
        # termina sozinho — e o Ctrl+C, quando acontece, ganha dele de volta no
        # `except`. Antes, o default mentia por omissão nas saídas D e E.
        estado: dict[str, object] = {
            "ended_by": "interrupt", "summary_de": None,
            # F5.3.2, item 12 do placar.
            "n_erros_pipeline": 0, "n_erros_pipeline_fatais": 0,
            "primeiro_erro_nao_fatal": None,
            # Bloco 25. Guarda a idempotência de `objectives_met`: o modelo
            # pode chamá-la quantas vezes quiser, a tela apita uma.
            "objetivos_relatados": False,
        }

        # Bloco 25 + sandbox. A declaracao mora em `voice/ferramentas.py`,
        # uma so, importada pelos DOIS backends. Duas copias cumpririam o
        # contrato no dia em que fossem escritas e parariam de cumprir na
        # primeira vez que uma mudasse -- em silencio, porque nada quebra
        # quando duas strings alemas discordam. Mesmo argumento de
        # `MARCA_DE` viver em `session/fronteira.py`.
        #
        # `portao`: o checador de `session/aovivo.py` amarrado ao coletor desta
        # sessão. `montar` chama `portao()` no handler; aqui só ligamos os dois.
        tools = ferramentas.montar(
            estado, config.canal,
            portao=((lambda: config.portao(transcripts.turns()))
                    if config.portao is not None else None),
        )

        llm = GeminiLiveLLMService(
            api_key=self._api_key,
            settings=GeminiLiveLLMService.Settings(
                model=config.model,
                system_instruction=config.system_prompt,
                voice=config.voice,
                language=config.language,
                vad=self._gemini_vad_params(),
                thinking=thinking_da_live(),
            ),
            tools=tools,
        )

        audio_buffer = AudioBufferProcessor(
            sample_rate=PIPELINE_SAMPLE_RATE,
            num_channels=1,
            buffer_size=AUDIO_FLUSH_BYTES,
            # `on_user_turn_audio_data` nunca dispararia: depende de
            # `UserStoppedSpeakingFrame`, que a Live API não emite. Ligar isto
            # daria a falsa impressão de que a gravação por turno funciona.
            enable_turn_audio=False,
            auto_start_recording=True,
        )

        user_wav = _WavWriter(user_audio_path, PIPELINE_SAMPLE_RATE)
        bot_wav = _WavWriter(bot_audio_path, PIPELINE_SAMPLE_RATE)

        @audio_buffer.event_handler("on_track_audio_data")
        async def _on_track_audio_data(_buf, user_audio, bot_audio, _rate, _ch):
            user_wav.write(user_audio)
            bot_wav.write(bot_audio)

        # ------------------------------------------------------ o portão da Live
        # `GeminiLiveLLMService._send_user_audio` DESCARTA todo áudio enquanto
        # `_ready_for_realtime_input` for False (`llm.py:1456-1466`), e esse
        # campo só vira True dentro de `_create_initial_response`
        # (`llm.py:1616`, `:1656`), que por sua vez só roda quando um
        # `LLMContextFrame` chega ao serviço (`llm.py:850-851` -> `_handle_context`).
        # Sem agregador de contexto no pipeline esse frame nunca existe: o
        # microfone funciona, o VAD local funciona, e **nada** chega ao Gemini.
        # É silencioso porque nenhuma dessas três coisas é um erro.
        #
        # Em 1.7.0 não existe mais `llm.create_context_aggregator()`; o par é
        # construído por `LLMContextAggregatorPair`. `realtime_service_mode=None`
        # se autoconfigura pelos metadados do serviço.
        #
        # NÃO passamos `vad_analyzer` em `LLMUserAggregatorParams`: ele criaria
        # um SEGUNDO VAD, que reemite `VADUserStartedSpeakingFrame` por conta
        # própria (`llm_response_universal.py:1178-1185`). Duas fontes de frame
        # de VAD contaminariam a fluência do D-4 com segmentos duplicados.
        #
        # ------------------------------------ por que o contexto NÃO nasce vazio
        # Abrir o portão e fazer a tutora falar primeiro são DUAS coisas, e um
        # `LLMContext()` vazio faz só a primeira. Medido no wheel: o serviço
        # calcula as mensagens duas vezes, com resultados diferentes.
        #
        #   1. `_handle_context` (`llm.py:909-911`) chama o adapter passando
        #      `system_instruction=` — e com isso um contexto vazio devolve UMA
        #      mensagem (a instrução vira turno de usuário). Não sendo vazio,
        #      pula o auto-semeio de `llm.py:936-947`.
        #   2. `_create_initial_response` (`llm.py:1612-1613`) recalcula SEM
        #      passar `system_instruction` — e aí o mesmo contexto vazio devolve
        #      `[]`. Cai em "No messages to seed convo with" (`llm.py:1614-1616`),
        #      marca `_ready_for_realtime_input = True` e **retorna sem pedir
        #      inferência**.
        #
        # Resultado exato da sessão 3: o áudio do aluno passou a chegar (o portão
        # abriu) e a tutora nunca abriu a boca antes de ele falar. Nenhum log de
        # erro, porque nenhuma das duas coisas é erro. Verificado rodando o
        # adapter direto: contexto vazio + `system_instruction` -> 1 mensagem;
        # contexto vazio sem ele -> `[]`.
        #
        # Com um turno de usuário de verdade, os dois cálculos concordam, e o
        # caminho de `llm.py:1633-1646` roda: `send_client_content(turn_complete=
        # True)` mais o "nudge" de `send_realtime_input` que o Gemini 3.x exige.
        context = LLMContext(messages=[{"role": "user", "content": config.kickoff_de}])
        aggregators = LLMContextAggregatorPair(context)

        pipeline = Pipeline([
            transport.input(),
            resampler,       # 48 kHz -> 16 kHz, antes de qualquer análise
            vad_processor,   # emite os frames de VAD (D-4)
            vad_tap,         # coleta os timestamps deles
            voz_vad,         # GUI: o aluno começou/parou de falar
            lat_vad,         # F3.1: o t=0 do voz-a-voz
            aggregators.user(),
            # O tap fica ENTRE o agregador e o serviço, não antes do agregador.
            # `LLMUserAggregator.process_frame` trata `TranscriptionFrame` e
            # **não** o reencaminha (`llm_response_universal.py:791-792`): ele o
            # consome. Como o serviço empurra esse frame UPSTREAM
            # (`llm.py:1903-1911`), tudo que estiver ANTES do agregador nunca o
            # vê. Foi assim que a sessão 3 fechou com 0 turnos apesar do
            # `[Transcription:user] [Hallo.]` no log.
            user_tap,        # TranscriptionFrame do aluno, UPSTREAM
            injetor,
            llm,
            # F3.4: conta o áudio da tutora ANTES do tap de texto, e a ordem é
            # o que dá sentido ao carimbo: quando um `TTSTextFrame` chega ao
            # `bot_tap`, todo o áudio que o precedeu já foi contado.
            audio_recebido,
            bot_tap,         # TTSTextFrame do tutor, DOWNSTREAM
            # F3.1: o áudio da tutora ACABANDO DE CHEGAR pelo websocket. Tem de
            # ficar antes do `transport.output()` — depois dele, a fila de
            # saída já teria sido paga e sumiria da decomposição.
            lat_servidor,
            transport.output(),
            # F3.1: e aqui ele já foi ESCRITO no PortAudio. O
            # `BaseOutputTransport` só empurra o frame adiante se
            # `write_audio_frame` devolveu verdadeiro (`base_output.py:906-915`),
            # então este ponto é "entregue ao dispositivo" de fato, e a
            # diferença para o tap de cima é a fila de saída.
            lat_saida,
            voz_saida,       # GUI: a tutora começou/parou de falar
            # F3.4 (C-F3-7): conta o que o dispositivo TOCOU e trunca o texto
            # da fala interrompida no mesmo ponto. Tem de ficar depois do
            # `transport.output()` — antes dele contaria a intenção, e é
            # exatamente a diferença entre as duas coisas que o C-F3-7 proíbe
            # de sumir.
            audio_reproduzido,
            # D-1: para ver os dois lados. A posição DEPOIS do
            # `transport.output()` também é C-F3-7: o `bot_raw.wav` só recebe
            # o frame que o `write_audio_frame` aceitou. Mover este processor
            # para cima grava a fala inteira de uma resposta interrompida, sem
            # erro nenhum. `tests/test_bargein.py` falha se isso acontecer.
            audio_buffer,
            aggregators.assistant(),
        ])

        worker = PipelineWorker(
            pipeline,
            params=PipelineParams(audio_in_sample_rate=PIPELINE_SAMPLE_RATE),
            # A sessão dura o que tiver de durar. Bloco 25: quem encerra é o
            # Bruno — Ctrl+C ou o botão da GUI, que é o mesmo sinal. A
            # `end_session` não existe mais e o teto de 25 min do prompt saiu
            # junto com ela; não sobrou nada que o modelo possa acionar.
            idle_timeout_secs=None,
        )

        # O que de fato dispara a abertura. O `LLMRunFrame` atravessa até
        # `aggregators.user()`, que emite o `LLMContextFrame` com o turno de
        # `kickoff_de` dentro — e é a presença desse turno, não o `LLMRunFrame`,
        # que faz o serviço pedir inferência (ver o bloco acima). O que a tutora
        # de fato diz vem da `system_instruction`: "Steig ohne Vorrede mit einer
        # konkreten Frage ein".
        # Precisa ser DEPOIS do StartFrame percorrer o pipeline, não antes.
        @worker.event_handler("on_pipeline_started")
        async def _abrir_conversa(w, _frame):
            await w.queue_frames([LLMRunFrame()])

        # F5.3.1. As saídas D e E do diagnóstico — ErrorFrame fatal virando
        # CancelFrame, ou EndFrame/StopFrame chegando ao sink — faziam
        # `runner.run` **retornar normalmente**, e o `ended_by` ficava no
        # default `interrupt`. Três saídas diferentes, um banco idêntico.
        #
        # Este handler só age enquanto ninguém pediu o fim: se algo já marcou,
        # o pipeline terminando depois é consequência, não causa. E o Ctrl+C
        # sobrescreve de volta no `except`, porque ele acontece antes e o
        # pipeline termina em seguida.
        #
        # Bloco 25: com a `end_session` desativada, `encerrada` só é setado por
        # erro não fatal — que segue desligado. Na prática o fim normal é
        # sempre `interrupt`, e `pipeline_end` passa a significar o que o nome
        # diz: o pipeline caiu sozinho, e ninguém pediu.
        @worker.event_handler("on_pipeline_finished")
        async def _fim_do_pipeline(_w, _frame):
            if estado["ended_by"] == "interrupt" and not encerrada.is_set():
                estado["ended_by"] = "pipeline_end"

        # F5.3.2 — o item H, que é o nº 12 do placar de falha silenciosa.
        #
        # O serviço da Live reconecta até `MAX_CONSECUTIVE_FAILURES = 3` e
        # depois chama `push_error(...)` **sem `fatal=True`** (`llm.py:1378`,
        # default em `frame_processor.py:681`). O worker faz `logger.warning` e
        # dá `break` no laço de recepção — e o pipeline **continua vivo com o
        # websocket morto**. Nada no banco registrava isso.
        #
        # O conserto não é patch no wheel: `on_pipeline_error` já dispara para
        # ErrorFrame fatal E não fatal (`worker.py:1150-1157`).
        @worker.event_handler("on_pipeline_error")
        async def _erro_do_pipeline(_w, frame):
            estado["n_erros_pipeline"] = int(estado["n_erros_pipeline"]) + 1
            fatal = bool(getattr(frame, "fatal", False))
            if fatal:
                estado["n_erros_pipeline_fatais"] = \
                    int(estado["n_erros_pipeline_fatais"]) + 1
                if config.canal:
                    config.canal("erro", fatal=True,
                                 texto=str(getattr(frame, "error", None)
                                           or frame)[:500])
                return
            texto = str(getattr(frame, "error", None) or frame)[:500]
            if estado["primeiro_erro_nao_fatal"] is None:
                estado["primeiro_erro_nao_fatal"] = texto
            # Na tela, e alto. O nono item do placar é uma tela em branco
            # durante 13 min de backup: a lição é não construir caminho mudo.
            logger.error(
                "ERRO NÃO FATAL no pipeline — o loop CONTINUA rodando e o "
                "websocket pode estar morto. Se a tutora parar de responder, "
                "é isto: {}", texto)
            # Bloco 10: e na TELA também. `logger.error` chega a quem está com
            # o terminal à vista; quem abriu a GUI para não ficar olhando o
            # terminal é justamente quem não veria. O 12º item do placar é
            # este erro num canal que ninguém lê.
            if config.canal:
                config.canal("erro", fatal=False, texto=texto)
            if ENCERRAR_EM_ERRO_NAO_FATAL:
                estado["ended_by"] = "error"
                encerrada.set()

        t0 = time.time()
        transcripts.mark_start(t0)
        vad_tap.mark_start(t0)
        lat.mark_start(t0)

        # Sessões 16 e 17: `handle_sigint=False`, e a razão é medida.
        #
        # Com `True`, o `WorkerRunner` **substitui o nosso handler de `SIGINT`**
        # assim que o pipeline sobe (`pipecat/workers/runner.py:499`, o ramo
        # Windows de `_setup_sigint`). Ou seja: o gate que o bloco 25 instalou
        # para `SIGINT` valia antes e depois do pipeline, e não durante — que é
        # a janela inteira em que alguém aperta Ctrl+C. `SIGBREAK` (o botão da
        # GUI) o pipecat não toca, e por isso ele chegava ao nosso handler — só
        # que ali o handler levantava `KeyboardInterrupt` de dentro do laço de
        # eventos, e é esse o travamento das duas sessões. Ver `session/
        # parada.py`, que tem a pilha medida.
        #
        # Com `False`, os dois sinais entram pelo MESMO handler, e esse handler
        # não levanta mais: ele pede o fim pelo caminho cooperativo abaixo.
        runner = WorkerRunner(handle_sigint=False)
        falha: BaseException | None = None

        async def _parar_quando_pedido():
            await encerrada.wait()
            await worker.stop_when_done()

        parador = asyncio.create_task(_parar_quando_pedido())
        # A partir daqui existe alguém a quem pedir o fim: o laço vivo e o
        # `encerrada` que o `parador` está esperando. É este registro que faz o
        # botão da GUI e o Ctrl+C caírem no caminho que as sessões 11, 12 e 15
        # usaram — o mesmo `stop_when_done` que a `end_session` usava — em vez
        # de subirem pela máquina do asyncio.
        parada.registrar(asyncio.get_running_loop(), encerrada)
        try:
            await runner.run(worker)
        except (KeyboardInterrupt, asyncio.CancelledError):
            # Ctrl+C é encerramento normal, não erro: o `finally` fecha os WAVs
            # e o record sai íntegro.
            #
            # Este ramo deixou de ser o caminho comum: com o pedido cooperativo,
            # `runner.run` **retorna** em vez de levantar. Ele fica porque a
            # janela de corrida continua existindo (o sinal pode chegar entre o
            # `registrar` e o primeiro `await`), e porque `CancelledError` ainda
            # pode vir de fora numa demolição.
            estado["ended_by"] = "interrupt"
            logger.info("sessão encerrada pelo usuário (Ctrl+C)")
        except BaseException as exc:  # noqa: BLE001
            falha = exc
            estado["ended_by"] = "error"
        finally:
            # Antes de qualquer outra coisa: ninguém mais tem a quem pedir o
            # fim. Um pedido que chegasse depois daqui setaria um `encerrada`
            # que ninguém espera mais, e o handler acharia que entregou.
            parada.limpar()
            # Se o fim foi pedido, quem encerrou foi o Bruno — mesmo que
            # `runner.run` tenha voltado normal, que é justamente o que o
            # caminho cooperativo faz. Sem isto, `on_pipeline_finished`
            # marcaria `pipeline_end` e o banco diria que o pipeline caiu
            # sozinho numa sessão que o Bruno encerrou no botão.
            if encerrada.is_set() and estado["ended_by"] == "pipeline_end":
                estado["ended_by"] = "interrupt"
            parador.cancel()
            with contextlib.suppress(BaseException):
                await parador
            t1 = time.time()
            vad_tap.close(at=t1)
            transcripts.close(at=t1)
            lat.close(at=t1)
            with contextlib.suppress(BaseException):
                await audio_buffer.stop_recording()
            user_wav.close()
            bot_wav.close()

        if falha is not None and _e_cota(falha):
            # Condição ESPERADA (§3: degrade, nunca quebre a sessão). O áudio
            # já está em disco e a sessão continua avaliável pelo batch.
            raise QuotaExceeded(
                "cota da Live API estourada (TPM). O áudio bruto de "
                f"{user_wav.bytes_written / 32000:.0f}s foi preservado em "
                f"{user_audio_path} e a sessão pode ser avaliada normalmente. "
                "A Live API não expõe `countTokens`: o teto só se descobre "
                "batendo nele."
            ) from falha

        # ------------------------------------------------- D-1, o ponto alto
        # Nada abaixo degrada em silêncio. Se o áudio bruto não existe, a sessão
        # é irrecuperável para fins pedagógicos: o transcript da Live não
        # substitui (D-2/R1), e sem áudio não há avaliação batch (D-3).
        if user_wav.error is not None:
            raise RecordingFailure(
                f"falha ao gravar o áudio bruto em {user_audio_path}: "
                f"{type(user_wav.error).__name__}: {user_wav.error}"
            ) from user_wav.error
        if user_wav.bytes_written == 0:
            raise RecordingFailure(
                f"nenhum áudio do usuário foi gravado em {user_audio_path}. "
                "A sessão não pode ser avaliada — o transcript da Live API não "
                "substitui o áudio bruto (ARCHITECTURE.md §7.2, D-1/D-2)."
            )

        if falha is not None:
            raise falha

        return ConversationRecord(
            backend=self.name,
            model=config.model,
            started_at=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
            duration_s=int(t1 - t0),
            user_audio_path=user_audio_path,
            bot_audio_path=bot_audio_path if bot_wav.bytes_written else None,
            session_dir=config.session_dir,
            turns=transcripts.turns(),
            vad_segments=vad_tap.segments,
            audio_sample_rate=PIPELINE_SAMPLE_RATE,
            audio_bytes=user_wav.bytes_written,
            vad_start_secs=self._vad.start_secs,
            vad_stop_secs=self._vad.stop_secs,
            ended_by=estado["ended_by"],
            summary_de=estado["summary_de"],
            n_erros_pipeline=estado["n_erros_pipeline"],
            n_erros_pipeline_fatais=estado["n_erros_pipeline_fatais"],
            primeiro_erro_nao_fatal=estado["primeiro_erro_nao_fatal"],
            # F5.3.3: os dois números. `vistos` conta a chegada do frame,
            # `efetivos` conta o corte que aconteceu. Zero e zero é resultado —
            # "não houve barge-in". Vistos > 0 com efetivos 0 é outra coisa: os
            # frames chegaram e não acharam fala aberta.
            barge_in_vistos=audio_reproduzido.vistos,
            barge_in_efetivos=len(transcripts.barge_ins),
            latency=LatencyRun(
                git_commit=commit_curto(),
                model=config.model,
                voice=config.voice,
                language=config.language,
                in_device=mic.name,
                in_host_api=mic.host_api,
                in_sample_rate=mic.sample_rate,
                out_device=spk.name if spk else None,
                out_host_api=spk.host_api if spk else None,
                out_sample_rate=spk.sample_rate if spk else None,
                out_channels=params.audio_out_channels if spk else None,
                pipeline_sample_rate=PIPELINE_SAMPLE_RATE,
                vad_start_secs=self._vad.start_secs,
                vad_stop_secs=self._vad.stop_secs,
                vad_confidence=self._vad.confidence,
                # Verificado no wheel: `vad_params.disabled` continua `None`
                # mesmo quando `_gemini_vad_params()` devolve sensibilidade
                # custom (`server_end_sensitivity`) — só a AJUSTAMOS, nunca a
                # desligamos. `_vad_disabled` continua falso (`llm.py:639`),
                # `activity_end` nunca é enviado (`llm.py:816`) e o fim do
                # turno segue sendo do servidor. No dia em que o projeto
                # passar a controlar a janela de atividade localmente, esta
                # linha vira `False` e as duas rodadas param de ser
                # comparáveis por engano.
                server_vad=True,
                keepalive_mixer=params.audio_out_mixer is not None,
                marks=lat.marcas(),
            ),
        )

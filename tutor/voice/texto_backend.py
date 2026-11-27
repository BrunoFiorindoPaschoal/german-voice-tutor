"""Sandbox — a MESMA tutora, com o aluno digitando em vez de falando.

### O que este backend é, e o que ele não é

É o segundo `ConversationBackend`, e existe para que o aluno simulado possa conversar em
alemão com a tutora e sondar as regras do `_METODE` de propósito — pedir a regra
de gramática (ela tem de recusar), falar português (ela não pode responder),
produzir um erro de caso limpo (sai recast ou explicação?). O Bruno, que está
tentando aprender, não faz nada disso; e os defeitos desse tipo custaram uma
sessão real cada até hoje.

**Não é um segundo aluno.** As sessões dele não são comparáveis às do Bruno, não
alimentam eixo nenhum, e vivem num banco separado (`data/sandbox/tutor.db`).
`v_experimento` as exclui por `backend` (migration 0060) como defesa em
profundidade atrás disso.

### A exigência que desenha tudo: a tutora é a MESMA

Literal, do Bruno: «o mesmo mecanismo, pra que as mudanças que você sentir façam
sentido pra mim também». Então **nada do lado dela muda**: mesma Live API, mesmo
`gemini_model_live`, mesma `system_instruction` vinda de `build_system_prompt`,
mesmas ferramentas (importadas de `voice/ferramentas.py`, uma declaração só para
os dois backends), **mesma modalidade de saída — áudio nativo**.

Ela fala em áudio, exatamente como fala para ele. O `bot_raw.wav` é gravado como
evidência de que foi isso mesmo que aconteceu. O que muda é só a entrada.

E isso não é um caminho inventado: **um turno de usuário em TEXTO dirigindo uma
inferência da Live API já é o mecanismo de produção**. É o que `kickoff_de` faz
para abrir toda sessão do Bruno (`live_backend.py:562`). O que este backend faz
é estender do primeiro turno para todos.

### O que fica FORA de alcance, e tem de ser dito em toda leitura

Tudo que é acústico: prosódia, hesitação, barge-in, VAD local, corte de fala,
latência voz-a-voz, sotaque, lusismo de pronúncia. Nenhum achado de sandbox pode
falar dessas coisas. `vad_segments` sai **vazio**, `latency` sai `None`,
`barge_in_*` saem zero — e nenhum deles é um buraco a preencher depois: são a
declaração de que aquilo não foi medido.

### Por que `user_audio_path` é `None`, e por que isso é o PONTO

D-1 diz que sem áudio bruto do aluno a sessão não é avaliável. Aqui o aluno não
fala, logo não há o que gravar, logo a sessão não é avaliável — e é exatamente o
que se quer: `sessions.audio_path` sai NULL e `evaluator/runner._audio`
(:186-191) recusa, junto com `_exige_avaliavel` (:204-252) recusando pelos zero
`vad_segments`. Dois portões independentes.

**A armadilha, medida no wheel:** `AudioBufferProcessor._sync_buffer_to_position`
(`audio_buffer_processor.py:283-286`) PREENCHE o buffer do usuário com silêncio
para casar com o do bot sempre que chega áudio do bot e ninguém está falando.
Gravar aquele buffer daria um `user_raw.wav` com `bytes_written > 0` de silêncio
puro, que **passaria** no portão D-1 e faria o avaliador aceitar uma sessão sem
medida nenhuma — o desastre das sessões 16/17, fabricado de propósito. Ver
`_on_track_audio_data` abaixo e `tests/test_sandbox.py`.

`LiveApiBackend` não é afrouxado em nada: o `RecordingFailure` dele continua onde
estava. Este backend não degrada D-1 — ele se declara fora dela.

### Como o turno do aluno entra, e por que o injetor é um processador

Medido no wheel, e **contra** a suposição óbvia: «append no `LLMContext` +
`LLMRunFrame`» funciona só no PRIMEIRO turno. `_handle_context`
(`gemini_live/llm.py:900`) ramifica em `if not self._context:`; na primeira vez
chama `_create_initial_response` e infere, na segunda cai no `else` (`:953-967`)
que só ajusta o contexto e **não dispara inferência nenhuma**. Teria falhado em
silêncio no turno 2.

Os dois caminhos que funcionam:

1. **`InputTextRawFrame`** (primário) — `llm.py:853-855` → `_send_user_text`
   (`:1503-1523`) → `session.send_realtime_input(text=...)`, que é **o mesmo
   `send_realtime_input` por onde o áudio do Bruno entra** (`:1471`). É o mais
   próximo possível de «mesmo mecanismo».
2. **`LLMMessagesAppendFrame`** (fallback) — `_create_single_response`
   (`:1658-1687`) → `send_client_content(turn_complete=True)` mais o nudge que o
   Gemini 3.x exige. Mesma forma do kickoff de produção.

O injetor é um `FrameProcessor` **entre `aggregators.user()` e o serviço**, e a
posição é obrigatória: `LLMUserAggregator` CONSOME `LLMMessagesAppendFrame`
(`llm_response_universal.py:799-800`) e o `push_context_frame()` dele cai no ramo
morto acima — enfileirar na cabeça do pipeline seria engolido em silêncio.
Estando ali, trocar de mecanismo é **uma linha**, e o teste
`test_injecao_de_turno_chega_ao_servico` trava a diferença.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import pathlib
import time

from loguru import logger
from pipecat.frames.frames import (
    InputTextRawFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMMessagesAppendFrame,
    LLMRunFrame,
    TranscriptionFrame,
    TTSStoppedFrame,
    TTSTextFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.workers.runner import WorkerRunner

from tutor.session import parada
from tutor.voice import ferramentas
from tutor.voice.interfaces import (
    BackendConfig,
    ConversationBackend,
    ConversationRecord,
    Turn,
)
from tutor.voice.live_backend import (
    AUDIO_FLUSH_BYTES,
    PIPELINE_SAMPLE_RATE,
    _WavWriter,
    thinking_da_live,
)
from tutor.voice.processors import TranscriptCollector, UserTranscriptTap

#: Quanto esperar, depois de um `LLMFullResponseEndFrame`, para ver se OUTRO
#: turno começa.
#:
#: Existe porque uma chamada de `objectives_met` produz **dois** turnos do
#: modelo em sequência (o round-trip da ferramenta), logo dois
#: `LLMFullResponseEndFrame`. Voltar no primeiro imprimiria meia resposta e
#: deixaria a outra metade chegando durante o `say` seguinte — a conversa
#: deslocada de meio turno, sem erro nenhum.
#:
#: **`NAO_CALIBRADO`**, da família de `_LEGENDA_POLL_S` e `turno.POLL_S`. O que
#: se sabe: o round-trip da ferramenta é local ao servidor e deve ser bem abaixo
#: disto. O que não se sabe é quanto.
#:
#: **MEDIDO em 2026-09-08, no swarm de sondas, e a janela FUNCIONOU**: nenhuma
#: resposta saiu pela metade, em 4 sessões. Mas ela revelou um efeito que não
#: estava previsto, e que é do INSTRUMENTO, não da tutora — ver
#: `DUPLICACAO_APOS_FERRAMENTA` logo abaixo.
QUIESCENCIA_S = 1.2

#: Um turno da tutora pode sair GRAVADO com DUAS emissões coladas — o mesmo
#: texto duplicado, ou duas respostas diferentes uma na outra, às vezes com
#: reemissão parcial do começo («Ah, das…Ah, das…» / «DeklinationSo, jetzt zum
#: Grammatikblock.DeklinationSo…»).
#:
#: **A CAUSA FOI MEDIDA em 2026-09-08 com o `RegistradorDeFrames`
#: (`TUTOR_SANDBOX_FRAMELOG=1`), e é a (b): `flush_bot` juntando dois conjuntos
#: de fragmentos.** A `output_transcription` de saída não é agregada por frase
#: (ver `processors.flush_bot`), e o servidor **não** emite `TTSStoppedFrame`
#: entre as duas emissões — então o `TranscriptCollector` acumula tudo no mesmo
#: `_bot_aberto` e fecha uma vez só. A hipótese (a) (a Live API reemitindo a
#: fala inteira como um SEGUNDO turno, com dois `TTSStoppedFrame`) **não
#: apareceu** em nenhuma das 3 sessões com log da rodada 4.
#:
#: **O GATILHO, também medido (`frames.jsonl` da sonda-d):** um turno do aluno
#: injetado ANTES de a resposta anterior fechar. Acontece quando um `say`
#: estoura `TIMEOUT_RESPOSTA_S` e o condutor manda o próximo turno enquanto a
#: tutora ainda fala. `dizer()` agora **espera o fim da resposta anterior,
#: com teto, antes de injetar** — o que separa as duas emissões em dois
#: turnos. O caso do round-trip de `objectives_met` é a mesma forma sem a
#: injeção do condutor no meio; a guarda de `dizer()` não o cobre, e para ele
#: continua valendo **marcar, não apagar** — deduplicar na gravação
#: reescreveria o que o modelo mandou, como em `production_events` e
#: `lt_matches`. Quem conta desconta na leitura
#: (`scripts/sonda_consolidar.py::_duplicado`, `scripts/sonda_frames.py`).
#:
#: **O que ele estraga se ninguém descontar:** toda contagem POR TURNO daquela
#: linha — perguntas, palavras, alvos — sai pelo DOBRO. Foi assim que a
#: primeira leitura da sonda A deu 1,78 pergunta por turno onde o número é
#: 1,67.
DUPLICACAO_APOS_FERRAMENTA = "causa medida (b); gatilho de injeção fechado em dizer()"

#: Qual dos dois caminhos verificados injeta o turno do aluno. Trocar isto é a
#: única mudança necessária se o primário não disparar inferência de verdade —
#: e é por isso que o injetor é um processador, e não uma chamada solta.
#: `"realtime"` = `InputTextRawFrame`; `"append"` = `LLMMessagesAppendFrame`.
MECANISMO = "realtime"

#: Liga o `RegistradorDeFrames`. DESLIGADO por padrão: uma sessão normal de
#: sandbox não escreve `frames.jsonl`, e o processador nem entra no pipeline.
#: Existe só para a rodada de swarm que for atrás da causa da
#: `DUPLICACAO_APOS_FERRAMENTA` (e da variante de fronteira) — ver a nota dela.
FRAMELOG_ENV = "TUTOR_SANDBOX_FRAMELOG"


def _framelog_ligado() -> bool:
    return os.environ.get(FRAMELOG_ENV, "").strip().lower() not in ("", "0",
                                                                    "false", "no")


class InjetorDeTurno(FrameProcessor):
    """Emite o turno do aluno DEPOIS do agregador de usuário.

    A posição é o desenho inteiro — ver o docstring do módulo. Como todo
    processador daqui, reencaminha tudo o que recebe: um que não empurre trava
    o pipeline, sempre, em qualquer caminho.
    """

    def __init__(self, mecanismo: str = MECANISMO, **kwargs):
        super().__init__(**kwargs)
        self._mecanismo = mecanismo

    async def injetar(self, texto: str) -> None:
        if self._mecanismo == "realtime":
            frame = InputTextRawFrame(text=texto)
        elif self._mecanismo == "append":
            frame = LLMMessagesAppendFrame(
                messages=[{"role": "user", "content": texto}],
                run_llm=True)
        else:
            raise ValueError(f"mecanismo desconhecido: {self._mecanismo!r}")
        await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    async def process_frame(self, frame, direction) -> None:
        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)


class FimDeTurnoTap(FrameProcessor):
    """Diz quando a tutora terminou de falar, para o `say` poder voltar.

    `_handle_msg_turn_complete` (`llm.py:1855-1883`) empurra `TTSStoppedFrame` e
    depois `LLMFullResponseEndFrame`. O `UserTranscriptTap` já fecha o turno no
    primeiro (`processors.py:424-426`), então quando o segundo chega aqui o
    turno **já está** em `bot_utterances` — a ordem importa e é por isso que
    este tap fica depois do `bot_tap`.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.fim = asyncio.Event()
        self.n_turnos = 0

    async def process_frame(self, frame, direction) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, LLMFullResponseStartFrame):
                # Um turno NOVO começou: o que estava fechado não era o fim.
                self.fim.clear()
            elif isinstance(frame, LLMFullResponseEndFrame):
                self.n_turnos += 1
                self.fim.set()
        await self.push_frame(frame, direction)

    async def esperar_fim(self, timeout_s: float) -> bool:
        """Espera o fim, e depois a quiescência. `False` = estourou o prazo."""
        limite = time.monotonic() + timeout_s
        while True:
            restante = limite - time.monotonic()
            if restante <= 0:
                return False
            try:
                await asyncio.wait_for(self.fim.wait(), timeout=restante)
            except asyncio.TimeoutError:
                return False
            # Fim visto. Se um turno NOVO começar dentro da janela de
            # quiescência, `process_frame` limpa o evento e voltamos a esperar.
            await asyncio.sleep(min(QUIESCENCIA_S, max(0.0, limite - time.monotonic())))
            if self.fim.is_set():
                return True


class RegistradorDeFrames(FrameProcessor):
    """Grava a sequência de frames DOWNSTREAM num `frames.jsonl`.

    Só entra no pipeline com `TUTOR_SANDBOX_FRAMELOG` ligado, e existe para uma
    coisa só: separar as duas causas da `DUPLICACAO_APOS_FERRAMENTA` (a Live API
    reemitindo `output_transcription`, ou `flush_bot` juntando dois conjuntos de
    fragmentos sem `TTSStoppedFrame` entre eles). A sequência crua de
    `LLMFullResponseStart/End`, `TTSTextFrame` e `TTSStoppedFrame` responde
    isso; `scripts/sonda_frames.py` faz a leitura.

    Não julga, não deduplica, não altera nada — reencaminha tudo, como todo
    processador daqui. Uma falha de escrita nunca derruba a conversa.
    """

    _INTERESSA = (
        LLMFullResponseStartFrame, LLMFullResponseEndFrame,
        TTSTextFrame, TTSStoppedFrame, TranscriptionFrame,
        InputTextRawFrame, LLMMessagesAppendFrame,
    )

    def __init__(self, destino: pathlib.Path, *, t0: float, **kwargs):
        super().__init__(**kwargs)
        self._destino = destino
        self._t0 = t0
        # Começa do zero: `seed --force` recopia o banco mas NÃO limpa
        # `sessions/000NN/`, e um `frames.jsonl` de uma run anterior faria
        # `sonda_frames.py` analisar a sequência errada — o mesmo argumento do
        # `descartar_obsoletos` para o `turno.control`.
        with contextlib.suppress(OSError):
            destino.unlink(missing_ok=True)

    async def process_frame(self, frame, direction) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, self._INTERESSA):
            texto = getattr(frame, "text", None)
            linha = {
                "ms": int((time.time() - self._t0) * 1000),
                "dir": direction.name,
                "tipo": type(frame).__name__,
                "texto": texto if isinstance(texto, str) else None,
            }
            try:
                with self._destino.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(linha, ensure_ascii=False) + "\n")
            except Exception:                                    # noqa: BLE001
                pass
        await self.push_frame(frame, direction)


class LiveTextoBackend(ConversationBackend):
    """A Live API com o aluno digitando. Ver o docstring do módulo."""

    name = "gemini_live_texto"

    def __init__(self, *, api_key: str, condutor_de=None,
                 mecanismo: str = MECANISMO):
        self._api_key = api_key
        #: Fábrica do condutor: recebe este backend e devolve uma corrotina que
        #: roda ao lado do pipeline e o dirige. Injetada, e não importada, para
        #: que `tutor/voice/` não dependa de `tutor/session/` — mesmo idioma de
        #: `sinais=aovivo.sinais_de` (`interfaces.py:91-93`).
        self._condutor_de = condutor_de
        self._mecanismo = mecanismo
        self._injetor: InjetorDeTurno | None = None
        self._nota = None
        self._fim: FimDeTurnoTap | None = None
        self._transcripts: TranscriptCollector | None = None
        #: Preenchido em `converse`. O condutor precisa dele para saber onde
        #: ficam `turno.control`/`turno.reply`, e ele só é conhecido quando a
        #: sessão nasce — o `session_id` vem do banco, não da config do backend.
        self.session_dir: pathlib.Path | None = None

    def turno_da_tutora(self) -> Turn | None:
        """O último turno dela, ou `None` se ela ainda não falou.

        Existe para o turno de ABERTURA, que ninguém pediu: o condutor precisa
        publicá-lo sem ter um `dizer()` correspondente.
        """
        if self._transcripts is None:
            return None
        for t in reversed(self._transcripts.turns()):
            if t.speaker == "tutor":
                return t
        return None

    async def esperar_abertura(self, timeout_s: float) -> Turn | None:
        """Espera a tutora abrir a conversa sozinha (o `kickoff_de`)."""
        if self._fim is None:
            raise RuntimeError("a sessão ainda não subiu")
        if not await self._fim.esperar_fim(timeout_s):
            return None
        return self.turno_da_tutora()

    async def healthy(self) -> bool:
        """Sempre saudável: não há microfone a resolver nem dispositivo a abrir.

        `tutor.voice.devices` não é importado neste módulo de propósito — uma
        sessão de sandbox não pode falhar por causa de áudio que ela não usa.
        """
        return True

    # ------------------------------------------------------- o turno do aluno
    async def dizer(self, texto: str, *, timeout_s: float) -> Turn | None:
        """Um turno do aluno. Devolve o turno da tutora, ou `None` se estourou.

        O turno do aluno é gravado chamando `add_user` **aqui**, e não passando
        o texto por um transcritor: a Live API só emite `TranscriptionFrame`
        upstream para áudio que ela transcreveu, e não há áudio. Passar o
        próprio texto por um caminho de ASR seria fabricar uma procedência.
        """
        if self._injetor is None or self._fim is None:
            raise RuntimeError("a sessão ainda não subiu")

        # NÃO injeta enquanto a resposta ANTERIOR ainda está aberta. Medido no
        # swarm de 2026-09-08 (`frames.jsonl` da sonda-d): quando um `say`
        # estoura o `timeout_s` e o condutor manda o próximo turno, a resposta
        # de antes segue transmitindo, o servidor NÃO emite `TTSStoppedFrame`
        # entre as duas, e `flush_bot` junta os dois conjuntos de fragmentos
        # (com reemissão parcial do começo — o «DeklinationSo…DeklinationSo…»)
        # num turno só de centenas de caracteres. Esperar o fim de antes,
        # com teto, separa as duas emissões em dois turnos. Se o servidor
        # travou de vez, o teto vence e o comportamento é o de hoje.
        if not self._fim.fim.is_set():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._fim.fim.wait(), timeout=timeout_s)

        antes = len(self._transcripts.bot_utterances)
        self._transcripts.add_user(texto, raw=None)
        self._fim.fim.clear()
        await self._injetor.injetar(texto)

        if not await self._fim.esperar_fim(timeout_s):
            return None
        novos = self._transcripts.turns()
        for t in reversed(novos):
            if t.speaker == "tutor":
                # `antes` guarda contra devolver o turno anterior quando a
                # tutora não disse nada novo — o que sairia como resposta dela
                # à minha fala sem ela ter falado.
                if len(self._transcripts.bot_utterances) > antes:
                    return await self._depois_da_nota(t, timeout_s)
                return None
        return None

    async def _depois_da_nota(self, t: Turn, timeout_s: float) -> Turn:
        """v10.2: se a fala dela pede nota (debriefing), injeta e espera a resposta.

        Aqui, e não no `apos_tutora` do coletor como na voz: o `say` seguinte
        não pode ser injetado com o debriefing ainda saindo (ver `dizer`).
        Devolve as duas falas juntas, para quem conduz ver as duas.
        """
        nota = self._nota(self._transcripts.turns()) if self._nota else None
        if not nota:
            return t
        antes = len(self._transcripts.bot_utterances)
        self._fim.fim.clear()
        await self._injetor.injetar(nota)
        if (not await self._fim.esperar_fim(timeout_s)
                or len(self._transcripts.bot_utterances) == antes):
            return t
        d = self._transcripts.turns()[-1]
        return dataclasses.replace(d, text_live=f"{t.text_live}\n\n{d.text_live}")

    async def converse(self, config: BackendConfig) -> ConversationRecord:
        config.session_dir.mkdir(parents=True, exist_ok=True)
        self.session_dir = config.session_dir
        self._nota = config.nota_apos_tutora
        bot_audio_path = config.session_dir / "bot_raw.wav"

        estado: dict[str, object] = {
            "ended_by": "interrupt", "summary_de": None,
            "n_erros_pipeline": 0, "n_erros_pipeline_fatais": 0,
            "primeiro_erro_nao_fatal": None,
            "objetivos_relatados": False,
        }
        encerrada = asyncio.Event()

        # O coletor nasce ANTES da declaração das ferramentas: o portão
        # observável de `objectives_met` (ver abaixo) precisa consultar
        # `transcripts.turns()` no handler, e amarrá-lo aqui é mais simples que
        # um closure com holder mutável. No `live_backend` a ordem já é esta.
        transcripts = TranscriptCollector(legenda=config.legenda,
                                          canal=config.canal,
                                          legenda_ligada=config.legenda_ligada,
                                          sinais=config.sinais)
        self._transcripts = transcripts

        # A MESMA declaração que o backend de voz usa. Ver `voice/ferramentas.py`
        # para por que ela não pode existir em duas cópias. `portao`: o checador
        # de `session/aovivo.py` amarrado ao coletor desta sessão.
        tools = ferramentas.montar(
            estado, config.canal,
            portao=((lambda: config.portao(transcripts.turns()))
                    if config.portao is not None else None),
        )

        # Construção idêntica à de `live_backend.py:408-418`, menos o `vad`: não
        # há `VadSettings` aqui, e `None` é o que o backend de voz passa quando
        # `server_end_sensitivity` é "padrao". O VAD do servidor decide fim de
        # turno de fala — e aqui não há fala do aluno para o servidor segmentar.
        llm = GeminiLiveLLMService(
            api_key=self._api_key,
            settings=GeminiLiveLLMService.Settings(
                model=config.model,
                system_instruction=config.system_prompt,
                voice=config.voice,
                language=config.language,
                vad=None,
                thinking=thinking_da_live(),
            ),
            tools=tools,
        )

        # Sem `contagem`: não há relógio de áudio tocado porque nada toca. `None`
        # significa "nada é truncado", que é o honesto — um corte por barge-in
        # não pode acontecer numa conversa em que o aluno não interrompe.
        # (`transcripts` já nasceu acima, antes de `ferramentas.montar`.)
        bot_tap = UserTranscriptTap(transcripts)
        injetor = InjetorDeTurno(self._mecanismo)
        fim_tap = FimDeTurnoTap()
        self._injetor, self._fim = injetor, fim_tap

        audio_buffer = AudioBufferProcessor(
            sample_rate=PIPELINE_SAMPLE_RATE, num_channels=1,
            buffer_size=AUDIO_FLUSH_BYTES,
            enable_turn_audio=False, auto_start_recording=True,
        )
        bot_wav = _WavWriter(bot_audio_path, PIPELINE_SAMPLE_RATE)

        @audio_buffer.event_handler("on_track_audio_data")
        async def _on_track_audio_data(_buf, _user_audio, bot_audio, _r, _c):
            # `_user_audio` é DESCARTADO de propósito, e não é esquecimento.
            #
            # `AudioBufferProcessor._sync_buffer_to_position`
            # (audio_buffer_processor.py:283-286) PREENCHE o buffer do usuário
            # com silêncio para casar com o do bot sempre que chega áudio do bot
            # e ninguém está falando. Gravá-lo daria um `user_raw.wav` com
            # `bytes_written > 0` de silêncio puro, que PASSARIA no portão D-1
            # de `live_backend.py:786` e faria `evaluator/runner._audio`
            # ACEITAR a sessão.
            #
            # Áudio fabricado é pior que áudio ausente: o primeiro produz
            # veredito sobre uma sessão sem medida, o segundo produz recusa.
            # É o desastre das sessões 16/17 esperando para ser reconstruído.
            # `tests/test_sandbox.py` falha se alguém "consertar" isto.
            bot_wav.write(bot_audio)

        # O contexto NÃO nasce vazio, pela mesma razão medida no wheel e escrita
        # em `live_backend.py:458-472`: contexto vazio abre o portão e **não**
        # pede inferência, e a tutora nunca abriria a boca.
        context = LLMContext(
            messages=[{"role": "user", "content": config.kickoff_de}])
        aggregators = LLMContextAggregatorPair(context)

        etapas = [
            aggregators.user(),
            # ENTRE o agregador e o serviço. Ver o docstring do módulo: na
            # cabeça do pipeline o frame do fallback seria consumido em silêncio.
            injetor,
            llm,
            bot_tap,       # TTSTextFrame/TTSStoppedFrame da tutora, DOWNSTREAM
        ]
        if _framelog_ligado():
            # Logo depois do `bot_tap`: vê exatamente os frames que o coletor
            # consumiu, na ordem em que ele os viu.
            etapas.append(RegistradorDeFrames(
                config.session_dir / "frames.jsonl", t0=time.time()))
        etapas += [
            fim_tap,       # depois do bot_tap: quando o fim chega, o turno já fechou
            audio_buffer,  # só o lado dela vira WAV
            aggregators.assistant(),
        ]
        pipeline = Pipeline(etapas)

        worker = PipelineWorker(
            pipeline, params=PipelineParams(
                audio_in_sample_rate=PIPELINE_SAMPLE_RATE),
            idle_timeout_secs=None,
        )

        @worker.event_handler("on_pipeline_started")
        async def _abrir_conversa(w, _frame):
            await w.queue_frames([LLMRunFrame()])

        @worker.event_handler("on_pipeline_finished")
        async def _fim_do_pipeline(_w, _frame):
            if estado["ended_by"] == "interrupt" and not encerrada.is_set():
                estado["ended_by"] = "pipeline_end"

        @worker.event_handler("on_pipeline_error")
        async def _erro_do_pipeline(_w, frame):
            estado["n_erros_pipeline"] = int(estado["n_erros_pipeline"]) + 1
            texto = str(getattr(frame, "error", None) or frame)[:500]
            if bool(getattr(frame, "fatal", False)):
                estado["n_erros_pipeline_fatais"] = \
                    int(estado["n_erros_pipeline_fatais"]) + 1
                if config.canal:
                    config.canal("erro", fatal=True, texto=texto)
                return
            if estado["primeiro_erro_nao_fatal"] is None:
                estado["primeiro_erro_nao_fatal"] = texto
            logger.error("ERRO NÃO FATAL no pipeline (sandbox): {}", texto)
            if config.canal:
                config.canal("erro", fatal=False, texto=texto)

        t0 = time.time()
        transcripts.mark_start(t0)

        runner = WorkerRunner(handle_sigint=False)
        falha: BaseException | None = None

        async def _parar_quando_pedido():
            await encerrada.wait()
            await worker.stop_when_done()

        parador = asyncio.create_task(_parar_quando_pedido())
        # O MESMO caminho cooperativo do botão da GUI e das sessões 11, 12 e 15.
        # `tutor sandbox end` chega aqui por `turno.control`, não por sinal:
        # `parada` é estado de processo e `pedir_fim()` só funciona de dentro.
        parada.registrar(asyncio.get_running_loop(), encerrada)

        conducao = None
        if self._condutor_de is not None:
            conducao = asyncio.create_task(self._condutor_de(self))

        try:
            await runner.run(worker)
        except (KeyboardInterrupt, asyncio.CancelledError):
            estado["ended_by"] = "interrupt"
            logger.info("sessão de sandbox encerrada pelo usuário")
        except BaseException as exc:  # noqa: BLE001
            falha = exc
            estado["ended_by"] = "error"
        finally:
            parada.limpar()
            if encerrada.is_set() and estado["ended_by"] == "pipeline_end":
                estado["ended_by"] = "interrupt"
            for tarefa in (parador, conducao):
                if tarefa is not None:
                    tarefa.cancel()
                    with contextlib.suppress(BaseException):
                        await tarefa
            t1 = time.time()
            bot_wav.close()

        if falha is not None:
            raise falha

        return ConversationRecord(
            backend=self.name,
            model=config.model,
            started_at=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
            duration_s=int(t1 - t0),
            # O ponto inteiro. Ver o docstring do módulo.
            user_audio_path=None,
            bot_audio_path=bot_audio_path if bot_wav.bytes_written else None,
            session_dir=config.session_dir,
            turns=transcripts.turns(),
            # Vazio é o PORTÃO, não um buraco: é o que faz `_exige_avaliavel`
            # recusar a sessão. Preenchê-lo com qualquer coisa derivada do texto
            # seria fabricar segmentação de um áudio que não existe.
            vad_segments=[],
            audio_sample_rate=PIPELINE_SAMPLE_RATE,
            audio_bytes=0,
            vad_start_secs=None,
            vad_stop_secs=None,
            ended_by=estado["ended_by"],
            summary_de=estado["summary_de"],
            n_erros_pipeline=estado["n_erros_pipeline"],
            n_erros_pipeline_fatais=estado["n_erros_pipeline_fatais"],
            primeiro_erro_nao_fatal=estado["primeiro_erro_nao_fatal"],
            # Zero, não `None`: `None` significaria "backend que não instrumenta"
            # e este instrumenta — a resposta é que barge-in não pode acontecer
            # numa conversa em que o aluno não interrompe.
            barge_in_vistos=0,
            barge_in_efetivos=0,
            # `None` porque latência voz-a-voz não existe aqui. O campo é
            # opcional exatamente para que um backend novo possa nascer sem ela
            # e não mentir dizendo zero (`interfaces.py:239-242`).
            latency=None,
        )

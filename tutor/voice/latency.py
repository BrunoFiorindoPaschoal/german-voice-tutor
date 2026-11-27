"""F3.1 — instrumentação de latência. MEDE, não otimiza.

Este módulo não muda o comportamento do loop de voz em nada. Ele carimba
instantes e os entrega ao `ConversationRecord`; quem os grava é
`tutor/session/latency.py`, e quem os lê é `tutor latency report`.

### As fronteiras REAIS, e as que o C-F3-4 pediu e não existem aqui

O contrato da fase nomeia seis etapas: fim de fala pelo VAD → requisição
enviada → 1º token do LLM → 1º byte de áudio do TTS → 1ª amostra entregue ao
dispositivo → 1ª amostra audível. Três delas **não têm contraparte** nesta
arquitetura, e o próprio C-F3-4 manda usar as reais e dizer quais são.

- **"requisição enviada" não existe.** O áudio do usuário é transmitido
  continuamente pelo websocket (`gemini_live/llm.py:1469`); não há um instante
  de envio. Pior: como `settings.vad` é `None` por default (`llm.py:528`) e o
  projeto nunca o define, `_vad_disabled` é falso e o serviço **nem sequer
  manda `activity_end`** (`llm.py:816`). Quem decide o fim do turno é o VAD do
  servidor do Gemini. Ver o cabeçalho da migration 0014 — a consequência sobre
  o C-F3-11 está lá.
- **"1º token do LLM" e "1º byte de TTS" são o mesmo instante.** O modelo é
  native-audio: `TTSStartedFrame` e o primeiro `TTSAudioRawFrame` saem da mesma
  função, uma linha um do outro (`llm.py:1815-1823`). Separá-los daria duas
  colunas com o mesmo número.
- **"1ª amostra audível" não é observável daqui.** O que se observa é a entrega
  ao PortAudio. Buffer do driver, MME e A2DP do JBL ficam depois disso, e só se
  medem por captura de volta — bloco 2. A parcela aparece no relatório com o
  nome dela e a palavra NÃO MEDIDA.

O que sobra é medível e é o que importa: do instante em que o Bruno parou de
falar até o áudio da tutora sair para o dispositivo, decomposto em rede+modelo
e fila de saída.

### O ciclo

Um ciclo é **uma resposta falada da tutora**. Ele abre no primeiro áudio que
chega do servidor e fecha no `TTSStoppedFrame`. O `vad_user_stopped` anterior é
puxado para dentro do ciclo e **consumido**: sem isso, duas respostas seguidas
da tutora dividiriam o mesmo fim de fala e a segunda mediria um número enorme
que nunca aconteceu.

Se não houver fim de fala pendente — a abertura da sessão, ou a tutora falando
por conta própria — o ciclo é gravado **sem** a marca. O relatório então o
exclui da mediana de voz-a-voz por construção, em vez de inventar um zero.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field

import tutor.compat  # noqa: F401  — DEVE vir antes do Pipecat. Ver o módulo.
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    Frame,
    TTSAudioRawFrame,
    TTSStoppedFrame,
    TTSTextFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

#: Onde cada tap fica no pipeline. O nome é o que o `LiveApiBackend` passa, e
#: existe para que um tap no lugar errado seja um erro de leitura e não um
#: número silenciosamente falso: `device_first_audio` medido ANTES do
#: `transport.output()` seria a fila de saída inteira desaparecendo da conta.
PONTO_VAD = "pos_vad"        # depois do VADProcessor, antes do serviço
PONTO_SERVIDOR = "pos_llm"   # depois do serviço da Live, antes da saída
PONTO_DISPOSITIVO = "pos_saida"  # depois do transport.output()

PONTOS = (PONTO_VAD, PONTO_SERVIDOR, PONTO_DISPOSITIVO)


def commit_curto() -> str | None:
    """O commit da rodada. C-F3-3: número sem commit ao lado não existe.

    Devolve `None` se o git não responder, em vez de levantar: uma sessão de
    conversa não pode morrer porque o repositório está num estado esquisito. O
    `None` fica visível no relatório, que é onde ele importa.
    """
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


@dataclass
class Ciclo:
    """Uma resposta falada da tutora, com os instantes que ela atravessou.

    Tudo em segundos de relógio monotônico-ish (`time.time()`, o mesmo que o
    resto do backend usa para o t0); a conversão para ms relativos acontece só
    na hora de sair, em `marcas()`.
    """

    idx: int
    marcas: dict[str, float] = field(default_factory=dict)

    def marcar(self, stage: str, t: float) -> None:
        """Primeira ocorrência vence — igual à UNIQUE da 0014.

        Repetição dentro do ciclo não é etapa nova. `server_last_audio` é a
        exceção e por isso não passa por aqui.
        """
        self.marcas.setdefault(stage, t)


class LatencyRecorder:
    """Onde os três taps depositam o que viram. Não fala com o banco.

    Espelha `TranscriptCollector`: os instantes que interessam passam em
    lugares diferentes do pipeline, e um `FrameProcessor` só pode ocupar um.
    """

    def __init__(self, *, t0: float | None = None):
        self._t0 = t0 if t0 is not None else time.time()
        self.ciclos: list[Ciclo] = []
        self._aberto: Ciclo | None = None
        #: (t_corrigido, t_decidido) do último fim de fala ainda não usado.
        self._vad_stop_pendente: tuple[float, float] | None = None
        #: (t_corrigido, t_decidido) do último início de fala.
        self._vad_start: tuple[float, float] | None = None
        #: O Silero vê fala aberta neste momento?
        self._falando = False

    def mark_start(self, t0: float) -> None:
        self._t0 = t0

    # ------------------------------------------------------------------ VAD
    def vad_started(self, *, decidido: float, start_secs: float) -> None:
        self._falando = True
        # Um início de fala INVALIDA o fim anterior: se o Bruno voltou a falar,
        # aquele silêncio não é mais o que precede a resposta da tutora.
        self._vad_stop_pendente = None
        self._vad_start = (decidido - start_secs, decidido)

    def vad_stopped(self, *, decidido: float, stop_secs: float) -> None:
        self._falando = False
        self._vad_stop_pendente = (decidido - stop_secs, decidido)

    # -------------------------------------------------------------- servidor
    def server_audio(self, t: float) -> None:
        """1º byte de áudio da tutora vindo do websocket. Abre o ciclo."""
        if self._aberto is None:
            self._aberto = Ciclo(idx=len(self.ciclos))
            if self._vad_stop_pendente is not None:
                corrigido, decidido = self._vad_stop_pendente
                self._aberto.marcar("vad_user_stopped", corrigido)
                self._aberto.marcar("vad_user_stopped_decided", decidido)
                if self._vad_start is not None:
                    self._aberto.marcar("vad_user_started", self._vad_start[0])
                # Consumido: uma segunda resposta da tutora não pode reclamar
                # o mesmo fim de fala.
                self._vad_stop_pendente = None
            if self._falando:
                # Hoje é ruído a registrar. No bloco 4 é o sinal de barge-in
                # espúrio, e vai ser medido a partir daqui.
                self._aberto.marcar("bot_audio_durante_fala", t)
        self._aberto.marcar("server_first_audio", t)
        # Último áudio se sobrescreve de propósito — é o único que anda.
        self._aberto.marcas["server_last_audio"] = t

    def server_text(self, t: float) -> None:
        if self._aberto is not None:
            self._aberto.marcar("server_first_text", t)

    def bot_stopped(self, t: float) -> None:
        if self._aberto is None:
            return
        self._aberto.marcar("bot_stopped", t)
        self.ciclos.append(self._aberto)
        self._aberto = None

    # ---------------------------------------------------------- dispositivo
    def device_audio(self, t: float) -> None:
        if self._aberto is not None:
            self._aberto.marcar("device_first_audio", t)

    def bot_started_speaking(self, t: float) -> None:
        if self._aberto is not None:
            self._aberto.marcar("bot_started_speaking", t)

    # -------------------------------------------------------------- saída
    def close(self, at: float | None = None) -> None:
        """Fecha um ciclo em aberto no fim da sessão.

        Acontece de verdade: Ctrl+C no meio de uma resposta. Sem isto, a última
        resposta some — e a última é justamente a que costuma ser a mais longa.
        """
        if self._aberto is None:
            return
        self._aberto.marcar("bot_stopped", at if at is not None else time.time())
        self.ciclos.append(self._aberto)
        self._aberto = None

    def marcas(self) -> list[tuple[int, str, int]]:
        """`(cycle_idx, stage, t_ms)` pronto para a 0014. Ordenado, estável.

        `round`, não `int`: truncar tira até 1 ms por marca, sempre para o
        mesmo lado. Numa etapa de 900 ms isso é ruído; no `piso_do_observador`,
        que existe justamente para conferir se a diferença bate com
        `stop_secs`, um viés sistemático de −1 ms faria a conferência falhar
        por um motivo que não tem nada a ver com o VAD.
        """
        saida: list[tuple[int, str, int]] = []
        for c in self.ciclos:
            for stage, t in sorted(c.marcas.items(), key=lambda kv: kv[1]):
                saida.append((c.idx, stage, round((t - self._t0) * 1000)))
        return saida


class LatencyTap(FrameProcessor):
    """Carimba instantes. Passivo: reencaminha SEMPRE, em qualquer caminho.

    Três instâncias entram no pipeline, com o mesmo `LatencyRecorder`, uma por
    ponto. O `ponto` não é decorativo — ver `PONTOS`.
    """

    def __init__(self, recorder: LatencyRecorder, ponto: str, **kwargs):
        super().__init__(**kwargs)
        if ponto not in PONTOS:
            raise ValueError(f"ponto {ponto!r} desconhecido; use um de {PONTOS}")
        self._r = recorder
        self._ponto = ponto

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        # `time.time()` fica DENTRO dos ramos, não no topo. Pelo tap do
        # dispositivo passa todo frame de áudio de saída — com o
        # KeepAliveMixer, isso é fluxo contínuo mesmo em silêncio. Carimbar o
        # relógio em cada um seria a medição pagando um custo que ela mesma vai
        # medir depois.
        #
        # DOWNSTREAM só: os frames de VAD são emitidos por `broadcast_frame()`,
        # ou seja, nas duas direções. Contar as duas dobraria tudo.
        if direction == FrameDirection.DOWNSTREAM:
            if self._ponto == PONTO_VAD:
                if isinstance(frame, VADUserStartedSpeakingFrame):
                    self._r.vad_started(decidido=frame.timestamp,
                                        start_secs=frame.start_secs)
                elif isinstance(frame, VADUserStoppedSpeakingFrame):
                    self._r.vad_stopped(decidido=frame.timestamp,
                                        stop_secs=frame.stop_secs)
            elif self._ponto == PONTO_SERVIDOR:
                if isinstance(frame, TTSAudioRawFrame):
                    self._r.server_audio(time.time())
                elif isinstance(frame, TTSTextFrame):
                    self._r.server_text(time.time())
                elif isinstance(frame, TTSStoppedFrame):
                    self._r.bot_stopped(time.time())
            elif self._ponto == PONTO_DISPOSITIVO:
                # Aqui o frame já passou por `write_audio_frame`: o
                # `BaseOutputTransport` só o empurra adiante se a escrita no
                # PortAudio deu certo (`base_output.py:906-915`). Os chunks
                # preservam a classe original (`base_output.py:598`), então
                # `TTSAudioRawFrame` distingue a fala da tutora do silêncio
                # que o KeepAliveMixer gera — que sai como
                # `OutputAudioRawFrame` puro.
                if isinstance(frame, TTSAudioRawFrame):
                    self._r.device_audio(time.time())
                elif isinstance(frame, BotStartedSpeakingFrame):
                    self._r.bot_started_speaking(time.time())

        # Sem isto o pipeline trava. Sempre, em qualquer caminho.
        await self.push_frame(frame, direction)

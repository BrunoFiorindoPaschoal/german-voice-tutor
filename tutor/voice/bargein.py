"""Barge-in — F3.4, e o cumprimento do C-F3-7.

O C-F3-7 diz: *o áudio gravado da tutora reflete o que foi **REPRODUZIDO**, não
o que foi gerado. Uma resposta interrompida não pode ser gravada inteira no
`bot_raw.wav` nem chegar inteira ao avaliador. Trunque áudio e texto no mesmo
ponto, e registre o ponto.*

São três afirmações, e elas têm três estados diferentes hoje. Vale separar.

### 1. O barge-in já FUNCIONA, e não foi este bloco que o ligou

Quem interrompe é o servidor. Verificado no wheel (`pipecat 1.7.0`): o serviço
lê `server_content.interrupted` e chama `broadcast_interruption()`
(`gemini_live/llm.py:1301-1313`), que empurra um `InterruptionFrame` para os
dois lados (`frame_processor.py:751-756`). Não há nada nosso a construir aí — e
dizer que "implementamos barge-in" seria falso.

### 2. O ÁUDIO já está correto, por construção — e é frágil de um jeito preciso

No `InterruptionFrame`, o `BaseOutputTransport` esvazia a fila de saída
(`base_output.py:551-571`): com mixer, `self._audio_queue.reset()`; sem mixer,
cancela e recria a task. Nos dois caminhos o áudio enfileirado **nunca é
escrito** — e o `BaseOutputTransport` só empurra o frame adiante se o
`write_audio_frame` devolveu verdadeiro (`base_output.py:906-915`).

Como o `AudioBufferProcessor` está **depois** do `transport.output()`, o
`bot_raw.wav` só recebe o que o dispositivo tocou. Isso não é sorte: é a
posição dele no pipeline. Mover o `audio_buffer` para antes do
`transport.output()` — que é a coisa mais natural do mundo a fazer se alguém
quiser "gravar o que o modelo gerou" — quebra o C-F3-7 sem erro nenhum.
`tests/test_bargein.py` falha se a ordem for trocada.

### 3. O TEXTO estava errado, e o próprio Pipecat documenta o porquê

`llm.py:2010-2015`, comentário deles, sobre a transcrição de saída:

    « on an interruption our recorded context will contain some text that was
      actually never spoken. »

É exatamente o modo de falha do C-F3-7. O `TTSTextFrame` é empurrado assim que
chega do servidor, e o servidor **manda o texto adiantado em relação ao áudio**.
Interrompida a fala, o áudio para; o texto já empurrado fica. O avaliador
receberia frases que o Bruno nunca ouviu, e a métrica de recast (F1.5)
compararia a correção dela com uma correção que não foi dita.

## Como o corte é feito, e qual é o erro dele

O relógio do corte é **áudio recebido**. Cada fragmento de texto é carimbado
com quanto áudio da tutora já havia chegado pelo websocket quando ele chegou; o
tap depois do `transport.output()` conta quanto áudio de fato foi escrito no
dispositivo. Na interrupção, sobrevive o texto cujo carimbo é menor ou igual ao
que foi reproduzido.

**O erro é conhecido e tem sinal.** O texto vem adiantado, então um fragmento
carimbado em X ms descreve áudio numa posição ≥ X ms. O corte portanto
**preserva de leve a mais** — pode sobrar uma última palavra que não chegou a
sair no fone. Ele nunca corta o que foi falado, que é o lado certo de errar: a
alternativa (cortar fala real) sumiria com produção do Bruno.

Nada é apagado em silêncio. O trecho descartado vai inteiro para
`session_turns.texto_nao_falado`, com `audio_reproduzido_ms` e
`audio_recebido_ms` ao lado. O ponto do corte é dado, não memória — é o que o
C-F3-7 quer dizer com «registre o ponto».
"""

from __future__ import annotations

from dataclasses import dataclass, field

import tutor.compat  # noqa: F401  — DEVE vir antes do Pipecat. Ver o módulo.
from pipecat.frames.frames import Frame, InterruptionFrame, TTSAudioRawFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


@dataclass
class Fragmento:
    """Um pedaço de texto da tutora, com o relógio de áudio no momento em que chegou."""

    texto: str
    audio_recebido_ms: int
    #: F6.18. O instante de PAREDE em que este pedaço chegou. Não entra no
    #: truncamento e não pode entrar: o corte é feito no relógio de ÁUDIO, e
    #: misturar os dois é o erro que o C-F3-7 existe para não repetir. Serve
    #: para uma coisa só — medir quanto o texto se adianta ao som, que é o
    #: número que a legenda sincronizada produz de graça.
    chegou_em: float = 0.0


@dataclass(frozen=True)
class Corte:
    """O resultado de truncar uma fala interrompida. Os dois lados, sempre."""

    falado: str
    nao_falado: str
    audio_reproduzido_ms: int
    audio_recebido_ms: int

    @property
    def houve_corte(self) -> bool:
        return bool(self.nao_falado)


def duracao_ms(n_bytes: int, sample_rate: int) -> int:
    """PCM 16-bit mono → milissegundos. Um lugar só para esta conta.

    Mono porque é o que o pipeline carrega: a saída só vira estéreo dentro do
    `write_audio_frame` (ver `tutor/voice/stereo.py`), depois de tudo isto.
    """
    if sample_rate <= 0:
        return 0
    return int(n_bytes / 2 * 1000 / sample_rate)


def truncar(
    fragmentos: list[Fragmento], audio_reproduzido_ms: int, audio_recebido_ms: int
) -> Corte:
    """Separa o que foi falado do que não foi. Ver o cabeçalho para o erro.

    Um fragmento carimbado **em** `audio_reproduzido_ms` sobrevive: ele chegou
    quando aquele áudio ainda estava por tocar, e tocou. O corte é `>`, não
    `>=` — com `>=`, uma fala não interrompida (em que os dois relógios batem)
    perderia o último fragmento sem nenhuma interrupção ter acontecido.
    """
    falado = "".join(f.texto for f in fragmentos
                     if f.audio_recebido_ms <= audio_reproduzido_ms)
    nao_falado = "".join(f.texto for f in fragmentos
                         if f.audio_recebido_ms > audio_reproduzido_ms)
    return Corte(
        falado=falado,
        nao_falado=nao_falado,
        audio_reproduzido_ms=audio_reproduzido_ms,
        audio_recebido_ms=audio_recebido_ms,
    )


@dataclass
class ContagemDeAudio:
    """Bytes de fala da tutora, contados nos dois pontos do pipeline.

    `recebido` é contado logo depois do serviço da Live; `reproduzido`, depois
    do `transport.output()`. A diferença entre os dois é o que a interrupção
    jogou fora, e é a única forma de saber quanto.
    """

    recebido_bytes: int = 0
    reproduzido_bytes: int = 0
    sample_rate: int = 0

    def recebido_ms(self) -> int:
        return duracao_ms(self.recebido_bytes, self.sample_rate)

    def reproduzido_ms(self) -> int:
        return duracao_ms(self.reproduzido_bytes, self.sample_rate)

    def zerar(self) -> None:
        self.recebido_bytes = 0
        self.reproduzido_bytes = 0


@dataclass
class EventoDeBargeIn:
    """Uma interrupção que de fato aconteceu. Vira linha de relatório."""

    t_ms: int
    audio_recebido_ms: int
    audio_reproduzido_ms: int
    palavras_nao_faladas: int


class AudioRecebidoTap(FrameProcessor):
    """Conta o áudio da tutora **chegando do websocket**. Fica depois do serviço.

    Filtra `TTSAudioRawFrame` e não `OutputAudioRawFrame`: com o
    `KeepAliveMixer` ligado, o transporte emite silêncio como
    `OutputAudioRawFrame` puro quando a fila esvazia (`base_output.py:853-858`).
    Contar isso seria contar silêncio como fala da tutora — e, pior, faria o
    relógio do corte andar enquanto ela está calada.
    """

    def __init__(self, contagem: ContagemDeAudio, **kwargs):
        super().__init__(**kwargs)
        self._c = contagem

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSAudioRawFrame) and direction == FrameDirection.DOWNSTREAM:
            self._c.recebido_bytes += len(frame.audio)
            self._c.sample_rate = frame.sample_rate
        await self.push_frame(frame, direction)


class AudioReproduzidoTap(FrameProcessor):
    """Conta o áudio que o dispositivo **de fato tocou**, e fecha o corte.

    Fica DEPOIS do `transport.output()`, e a posição é o invariante: ali só
    chega o frame que o `write_audio_frame` aceitou. Antes do
    `transport.output()` este tap contaria a intenção, não o som.

    É ele quem trata o `InterruptionFrame`, e também por posição: quando o
    frame chega aqui, todo o áudio escrito antes dele já foi contado.
    """

    #: F5.3.3 — os `InterruptionFrame` que chegaram aqui, cortando ou não.
    #:
    #: Existe porque `interromper()` devolve `None` quando não há fala da
    #: tutora aberta, e esse `None` não era contado em lugar nenhum. Sem os
    #: dois números, «não houve barge-in» e «o corte não disparou» são
    #: indistinguíveis — e as 9 sessões existentes têm `interrompida = 1` em
    #: **0 dos 310 turnos**, que é exatamente o dado ambíguo.
    #:
    #: A diferença `vistos − efetivos` é a resposta.
    vistos: int

    def __init__(self, contagem: ContagemDeAudio, collector,
                 canal=None, **kwargs):
        super().__init__(**kwargs)
        self._c = contagem
        self._collector = collector
        #: F6.18. O canal ao vivo, para o evento `bargein` — que estava na
        #: lista fechada de `canal.TIPOS` desde o bloco 10 e **nunca teve
        #: emissor**. A sessão 13 escreveu 62 eventos e nenhum deles era
        #: `bargein`; só `replay.py` os reconstruía, do banco, depois. Uma tela
        #: validada por replay é uma tela validada com eventos que a sessão ao
        #: vivo não produz.
        self._canal = canal
        self.vistos = 0

    def _liberar(self) -> None:
        """Solta o texto cujo áudio já tocou. Nunca derruba o pipeline.

        O `except` é o mesmo argumento do `_ao_canal`: legenda é observação, e
        um erro dentro dela não pode matar a conversa que ela está narrando.
        Aqui ele é ainda mais estrito, porque este processador está no caminho
        do ÁUDIO — levantar aqui pararia a fala.
        """
        try:
            self._collector.liberar_ate(self._c.reproduzido_ms())
        except Exception:                                        # noqa: BLE001
            pass

    def _ao_canal(self, tipo: str, **campos) -> None:
        if self._canal is None:
            return
        try:
            self._canal(tipo, **campos)
        except Exception:                                        # noqa: BLE001
            pass

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, TTSAudioRawFrame):
                self._c.reproduzido_bytes += len(frame.audio)
                if not self._c.sample_rate:
                    self._c.sample_rate = frame.sample_rate
                # F6.18. A legenda sai daqui, e só daqui: este é o único ponto
                # do pipeline que sabe o que de fato TOCOU. Soltar texto em
                # qualquer ponto anterior seria soltar a intenção — e a
                # intenção chega ~1,2 s antes do som, que é roteiro, não
                # legenda. O custo é uma comparação de inteiros por frame.
                self._liberar()
            elif isinstance(frame, InterruptionFrame):
                # Conta ANTES de tentar cortar: o que este número mede é a
                # chegada do frame, não o sucesso do corte.
                self.vistos += 1
                ev = self._collector.interromper(
                    audio_reproduzido_ms=self._c.reproduzido_ms(),
                    audio_recebido_ms=self._c.recebido_ms(),
                )
                # `efetivo=False` quando `interromper()` devolveu `None`: o
                # frame chegou e não havia fala aberta para cortar. É a
                # diferença `vistos − efetivos` do F5.3.3, agora visível ao
                # vivo — 21 vistos e 0 efetivos em 13 sessões, e sem os dois
                # números «não houve barge-in» e «o corte não disparou» são a
                # mesma tela.
                self._ao_canal(
                    "bargein", efetivo=ev is not None,
                    palavras_nao_faladas=(ev.palavras_nao_faladas
                                          if ev else 0),
                    audio_reproduzido_ms=(ev.audio_reproduzido_ms
                                          if ev else None))
                self._c.zerar()
        await self.push_frame(frame, direction)


@dataclass
class RelatorioDeBargeIn:
    """O que uma sessão teve de interrupção. Insumo do relatório, não do veredito."""

    eventos: list[EventoDeBargeIn] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.eventos)

    @property
    def palavras_descartadas(self) -> int:
        return sum(e.palavras_nao_faladas for e in self.eventos)

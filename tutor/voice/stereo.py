"""Saída em ESTÉREO — F3.3 (PP-2, aprovado pelo Bruno em 2026-08-06).

O bloco 2 mediu, capturando de volta no endpoint, que a distorção da saída era
de **contagem de canais**, não de host API:

| candidato          | pico (seno de 440 Hz) | THD+N     | veredito |
|--------------------|-----------------------|-----------|----------|
| MME mono           | 440,2 Hz              | −64,7 dB  | limpo    |
| MME estéreo        | 440,3 Hz              | −68,1 dB  | limpo    |
| **WASAPI mono**    | **903,4 Hz**          | **+25,6 dB** | **DISTORCIDO** |
| **WASAPI estéreo** | 440,3 Hz              | **−72,2 dB** | **o mais limpo** |

O projeto emitia mono, e era só por isso que o WASAPI soava quebrado desde
2026-08-05. Com estéreo ele é o melhor dos quatro candidatos, e de quebra o
buffer até o endpoint cai de ~22 ms (MME) para ~6 ms.

### Por que a duplicação acontece AQUI e não num `FrameProcessor`

Foi a primeira tentativa e ela está errada. Três fatos do wheel instalado
(`pipecat 1.7.0`), verificados, não supostos:

1. `SOXRStreamAudioResampler` é **mono only** — `num_channels=1` fixo na
   construção do stream (`audio/resamplers/soxr_stream_resampler.py:70`, e o
   docstring da classe diz isso em letras). Entregar estéreo intercalado a ele
   é reamostrar `[x0,x0,x1,x1,…]` como se fosse um sinal só.
2. `BaseOutputTransport.handle_audio_frame` reamostra **depois** de nós
   (`base_output.py:589-591`) e **nunca** mexe na contagem de canais: o chunk
   sai com `num_channels=frame.num_channels` (`:701`). Ou seja, não há ponto do
   pipeline em que alguém conserte um estéreo que chegue cedo demais.
3. O frame continua descendo **depois** do `transport.output()` e é ali que o
   `AudioBufferProcessor` o pega para escrever o `bot_raw.wav` — com outro
   resampler mono (`audio_buffer_processor.py:458-460`). Um frame estéreo
   chegando lá produziria um WAV com a voz da tutora em velocidade errada, sem
   erro nenhum. É o modo de falha dominante do projeto, de novo.

Daí o desenho: **o pipeline inteiro continua mono, e só o dispositivo é
estéreo.** A duplicação é a última coisa que acontece, dentro do
`write_audio_frame`, sobre uma cópia — o frame original segue mono para quem
vem depois. Consequência que importa para o bloco 4: o C-F3-7 continua valendo
de graça, porque o `BaseOutputTransport` só empurra o frame adiante se o
`write_audio_frame` devolveu verdadeiro (`base_output.py:906-915`), e o que ele
empurra é o mono de sempre.

### O que ISTO custa, declarado

`audio_out_channels=2` faz o `BaseOutputTransport` dobrar o chunk de saída:
`audio_bytes_10ms = (taxa/100) * canais * 2` (`base_output.py:134`). Como o
buffer dele guarda o áudio **mono**, o chunk passa a valer 20 ms de fala em vez
de 10 ms. É granularidade da fila de saída, não latência de rede — e a parcela
que mostra isso é `fila_de_saida`, mediana 70 ms na run 1. A comparação honesta
é a run 2, e o C-F3-12 já a exige de qualquer forma: `out_host_api` e
`out_channels` mudaram, então a run 1 e a run 2 **não são comparáveis** e o
`tutor latency compare` vai dizer isso sozinho.
"""

from __future__ import annotations

import numpy as np
import pyaudio
from pipecat.frames.frames import OutputAudioRawFrame
from pipecat.transports.local.audio import (
    LocalAudioOutputTransport,
    LocalAudioTransport,
    LocalAudioTransportParams,
)
from pipecat.processors.frame_processor import FrameProcessor


def duplicar_canais(pcm: bytes) -> bytes:
    """PCM 16-bit mono → estéreo intercalado, com L = R.

    `np.repeat` sobre int16 é a intercalação: `[a, b]` vira `[a, a, b, b]`.

    Byte ímpar sobrando é **descartado** em vez de completado com zero. Um zero
    inventado no meio de uma amostra desloca a fase de todo o resto do bloco em
    meia amostra, e o defeito apareceria como chiado — não como erro. Descartar
    perde 1/44100 s de áudio e não desalinha nada. Na prática não ocorre: os
    chunks do `BaseOutputTransport` são múltiplos de `(taxa/100)*canais*2`.
    """
    if len(pcm) % 2:
        pcm = pcm[: len(pcm) - 1]
    mono = np.frombuffer(pcm, dtype="<i2")
    return np.repeat(mono, 2).tobytes()


class SaidaEstereo(LocalAudioOutputTransport):
    """Escreve estéreo no dispositivo a partir do frame mono do pipeline.

    A cópia é deliberada: `frame.audio` **não** é mutado, porque o mesmo objeto
    segue descendo para o `AudioBufferProcessor` (ver o cabeçalho do módulo).
    """

    async def write_audio_frame(self, frame: OutputAudioRawFrame) -> bool:
        copia = OutputAudioRawFrame(
            audio=duplicar_canais(frame.audio),
            sample_rate=frame.sample_rate,
            num_channels=2,
        )
        copia.transport_destination = frame.transport_destination
        return await super().write_audio_frame(copia)


class TransporteComSaidaEstereo(LocalAudioTransport):
    """`LocalAudioTransport` cuja saída é `SaidaEstereo`. A entrada não muda.

    Existe porque `LocalAudioTransport.output()` instancia a classe concreta
    direto (`transports/local/audio.py:229`), sem ponto de extensão.
    """

    def output(self) -> FrameProcessor:
        if not self._output:
            self._output = SaidaEstereo(self._pyaudio, self._params)
        return self._output


def montar_transporte(params: LocalAudioTransportParams) -> LocalAudioTransport:
    """O transporte certo para `params.audio_out_channels`.

    Mono continua usando o transporte de fábrica: a Fase 1 e a Fase 2 inteiras
    rodaram nele, e manter o caminho antigo intacto é o que torna a volta ao
    MME mono uma linha de `.env` em vez de um revert.
    """
    if params.audio_out_channels == 2:
        return TransporteComSaidaEstereo(params)
    return LocalAudioTransport(params)


def canais_suportados(idx: int) -> int:
    """Quantos canais de saída o dispositivo declara. Só para a mensagem de erro."""
    pa = pyaudio.PyAudio()
    try:
        return int(pa.get_device_info_by_index(idx)["maxOutputChannels"])
    finally:
        pa.terminate()

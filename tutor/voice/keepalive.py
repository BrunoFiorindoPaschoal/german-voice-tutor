"""Mantém o fone acordado entre as falas do tutor.

Sintoma relatado na sessão 5: **a primeira sílaba de cada fala sai cortada.**

Causa: fone Bluetooth. O A2DP derruba o link depois de alguns segundos sem
áudio e leva ~100–300 ms para religar; esse tempo sai do começo da fala. Na
sessão 5 os intervalos entre as falas da tutora foram de 16 s, 20 s e 71 s —
tempo de sobra para o link dormir toda vez. Não é bug do Pipecat nem do Gemini:
o áudio sai íntegro do pipeline (é o que `bot_raw.wav` grava, antes do
dispositivo) e é o driver que come o começo.

Conserto: nunca deixar o fluxo de saída secar. O `BaseOutputTransport` tem um
caminho pronto para isso — com um mixer instalado, o laço de saída passa de
`without_mixer` (que **espera** por frame) para `with_mixer`, que gera um frame
de silêncio sempre que a fila está vazia (`base_output.py:833-861`). O link
nunca fica ocioso e não há o que religar.

Este mixer não mistura nada: devolve o áudio como veio. Todo o efeito está em
existir, porque é a presença dele que troca o laço.

Custo, para ficar dito: o transporte passa a escrever continuamente e o
`AudioBufferProcessor` passa a ver esse silêncio, então `bot_raw.wav` cresce
para a duração inteira da sessão em vez de só os trechos de fala. Isso não
atrapalha o D-1 — o `AudioBufferProcessor` já preenchia os vãos com silêncio
para manter a faixa alinhada ao relógio (`audio_buffer_processor.py:330-353`);
o que muda é o tamanho do arquivo, não o alinhamento.
"""

from __future__ import annotations

import tutor.compat  # noqa: F401  — DEVE vir antes do Pipecat. Ver o módulo.
from pipecat.audio.mixers.base_audio_mixer import BaseAudioMixer
from pipecat.frames.frames import MixerControlFrame


class KeepAliveMixer(BaseAudioMixer):
    """Mixer de identidade. Existe para o transporte não deixar a saída secar."""

    async def start(self, sample_rate: int) -> None:
        self._sample_rate = sample_rate

    async def stop(self) -> None:
        pass

    async def process_frame(self, frame: MixerControlFrame) -> None:
        # Não há nada para controlar: o mixer não tem estado nem volume.
        pass

    async def mix(self, audio: bytes) -> bytes:
        return audio

"""Corta o áudio bruto da sessão nos limites de fala do VAD local.

É a peça que torna o F1.5 possível. Alinhar duas transcrições de 8 s é
tratável; de 10 minutos, não é — e é o alinhamento que dá erro ↔ região de
áudio, exatamente o que R3 diz que a Live API não entrega.

Três decisões que não são detalhe:

1. **A margem.** Os limites de `vad_segments` já vêm descontados de
   `start_secs`/`stop_secs`, ou seja, apontam para onde a fala de fato começa e
   termina. Cortar exatamente ali decapita o primeiro fonema — e o primeiro
   fonema é justamente onde mora o sinal de I-3 (`Regelkreis` → `Hägelkreis`, R
   inicial virando H). Por isso `MARGEM_MS` de folga dos dois lados.

2. **A fusão.** Uma hesitação parte a fala em dois segmentos separados por
   ~400 ms. Transcritos isolados, viram dois pedaços sem sentido sintático e o
   erro de Wortstellung some (ele só existe na frase inteira). Segmentos
   separados por menos de `GAP_FUSAO_MS` viram um só.

3. **O piso e o teto.** Segmento curto demais não dá contexto para nenhuma
   engine — a C2 depende do `initial_prompt` agir sobre uma frase. Longo demais
   volta ao problema do alinhamento. Os dois limites são explícitos e ficam
   registrados no resultado, não escondidos numa constante sem nome.

Nada aqui chama API. É determinístico e testável sem cota, de propósito.
"""

from __future__ import annotations

import pathlib
import wave
from dataclasses import dataclass

#: Folga em cada ponta do corte. Ver decisão 1 no topo do módulo.
MARGEM_MS = 250

#: Silêncio abaixo disto não separa segmentos: é hesitação, não fim de fala.
#: Fica ACIMA de `stop_secs` (280 ms) e ABAIXO de `inter_turn_silence_ms` de
#: propósito — o que o VAD chama de fim de turno é justamente o que queremos
#: costurar de volta, sem engolir a pausa longa que o F1.4 conta como hesitação.
GAP_FUSAO_MS = 600

#: Segmento menor que isto não vai para as engines. Não é descarte silencioso:
#: entra em `descartados` do resultado, com a duração, para aparecer no relatório.
MIN_DURACAO_MS = 700

#: Acima disto o segmento é partido. Ver decisão 3.
MAX_DURACAO_MS = 30_000


@dataclass(frozen=True)
class Segmento:
    """Um pedaço de áudio pronto para as duas engines."""

    idx: int
    t_start_ms: int
    t_end_ms: int
    path: pathlib.Path
    #: Índices dos `vad_segments` originais que foram fundidos neste.
    fundidos: tuple[int, ...]

    @property
    def duracao_ms(self) -> int:
        return self.t_end_ms - self.t_start_ms


@dataclass(frozen=True)
class Descartado:
    idx_vad: int
    duracao_ms: int
    motivo: str


@dataclass(frozen=True)
class Corte:
    segmentos: list[Segmento]
    descartados: list[Descartado]
    sample_rate: int
    #: Duração total do WAV, para o relatório poder dizer quanto do áudio
    #: efetivamente foi para as engines.
    audio_ms: int


def fundir(
    limites: list[tuple[int, int, int]],
    *,
    gap_ms: int = GAP_FUSAO_MS,
    max_ms: int = MAX_DURACAO_MS,
) -> list[tuple[int, int, tuple[int, ...]]]:
    """`(idx, t_start, t_end)` → `(t_start, t_end, idx originais)`.

    Função pura, separada do arquivo de propósito: a regra de fusão é o que
    mais tende a mudar quando `inter_turn_silence_ms` mudar, e ela precisa ser
    testável sem gravar WAV nenhum.
    """
    if not limites:
        return []

    saida: list[tuple[int, int, list[int]]] = []
    for idx, ini, fim in sorted(limites, key=lambda t: t[1]):
        if saida and ini - saida[-1][1] < gap_ms and (fim - saida[-1][0]) <= max_ms:
            anterior_ini, _, idxs = saida[-1]
            idxs.append(idx)
            saida[-1] = (anterior_ini, fim, idxs)
        else:
            saida.append((ini, fim, [idx]))

    return [(a, b, tuple(c)) for a, b, c in saida]


def cortar(
    audio_path: pathlib.Path,
    limites: list[tuple[int, int, int]],
    destino: pathlib.Path,
    *,
    margem_ms: int = MARGEM_MS,
    min_ms: int = MIN_DURACAO_MS,
) -> Corte:
    """Escreve um WAV por segmento fundido. Não chama API nenhuma.

    Os offsets de `limites` são relativos ao **início da sessão**, que é
    também o início do WAV: `AudioBufferProcessor` preenche os vãos com
    silêncio para manter a faixa alinhada ao relógio
    (`audio_buffer_processor.py:330-353`). Sem esse alinhamento, um corte por
    tempo apontaria para o lugar errado depois da primeira pausa.
    """
    destino.mkdir(parents=True, exist_ok=True)

    with wave.open(str(audio_path)) as fh:
        sample_rate = fh.getframerate()
        canais = fh.getnchannels()
        largura = fh.getsampwidth()
        total_frames = fh.getnframes()
        pcm = fh.readframes(total_frames)

    bytes_por_ms = sample_rate * canais * largura / 1000
    audio_ms = int(total_frames / sample_rate * 1000)

    segmentos: list[Segmento] = []
    descartados: list[Descartado] = []

    for i, (ini, fim, idxs) in enumerate(fundir(limites)):
        if fim - ini < min_ms:
            descartados.append(
                Descartado(idx_vad=idxs[0], duracao_ms=fim - ini, motivo="curto")
            )
            continue

        # A margem é folga de corte, não invenção de áudio: fica presa ao que o
        # arquivo tem. Um segmento no fim da sessão não ganha silêncio de graça.
        a = max(0, ini - margem_ms)
        b = min(audio_ms, fim + margem_ms)

        recorte = pcm[int(a * bytes_por_ms):int(b * bytes_por_ms)]
        if not recorte:
            descartados.append(
                Descartado(idx_vad=idxs[0], duracao_ms=fim - ini, motivo="fora_do_audio")
            )
            continue

        path = destino / f"seg{i:03d}.wav"
        with wave.open(str(path), "wb") as out:
            out.setnchannels(canais)
            out.setsampwidth(largura)
            out.setframerate(sample_rate)
            out.writeframes(recorte)

        segmentos.append(
            Segmento(idx=i, t_start_ms=a, t_end_ms=b, path=path, fundidos=idxs)
        )

    return Corte(
        segmentos=segmentos,
        descartados=descartados,
        sample_rate=sample_rate,
        audio_ms=audio_ms,
    )

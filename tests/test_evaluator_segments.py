"""Corte do áudio nos limites do VAD. Determinístico, sem API."""

from __future__ import annotations

import pathlib
import tempfile
import wave

from tutor.evaluator.segments import (
    GAP_FUSAO_MS,
    MARGEM_MS,
    cortar,
    fundir,
)


def test_hesitacao_nao_parte_a_frase():
    """Gap curto é hesitação, não fim de fala.

    Transcritos isolados, os dois pedaços perdem a sintaxe — e um erro de
    Wortstellung só existe na frase inteira.
    """
    assert fundir([(0, 0, 2000), (1, 2300, 4000)]) == [(0, 4000, (0, 1))]


def test_silencio_longo_separa():
    r = fundir([(0, 0, 2000), (1, 2000 + GAP_FUSAO_MS + 1, 4000)])
    assert [(a, b) for a, b, _ in r] == [(0, 2000), (2601, 4000)]


def test_fusao_respeita_o_teto():
    """Sem teto, uma sessão inteira de fala contínua viraria um segmento só —
    e voltaríamos ao problema de alinhamento que o corte existe para evitar."""
    r = fundir([(0, 0, 25000), (1, 25100, 40000)], max_ms=30000)
    assert len(r) == 2


def _wav(path: pathlib.Path, ms: int, rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"\x01\x00" * int(rate * ms / 1000))


def test_corte_escreve_um_wav_por_segmento_com_margem():
    d = pathlib.Path(tempfile.mkdtemp())
    origem = d / "user_raw.wav"
    _wav(origem, 20000)

    corte = cortar(origem, [(0, 3000, 5000), (1, 12000, 15000)], d / "segs")

    assert len(corte.segmentos) == 2
    assert corte.audio_ms == 20000
    for seg in corte.segmentos:
        assert seg.path.exists()
        with wave.open(str(seg.path)) as f:
            dur = f.getnframes() / f.getframerate() * 1000
        # A margem entra dos dois lados.
        assert abs(dur - (seg.duracao_ms)) < 2
    assert corte.segmentos[0].t_start_ms == 3000 - MARGEM_MS
    assert corte.segmentos[0].t_end_ms == 5000 + MARGEM_MS


def test_segmento_curto_e_descartado_com_motivo_visivel():
    """Descarte silencioso viraria 'o avaliador não achou nada' no relatório."""
    d = pathlib.Path(tempfile.mkdtemp())
    origem = d / "user_raw.wav"
    _wav(origem, 10000)

    corte = cortar(origem, [(0, 1000, 1300)], d / "segs")

    assert corte.segmentos == []
    assert [x.motivo for x in corte.descartados] == ["curto"]
    assert corte.descartados[0].duracao_ms == 300


def test_margem_nao_inventa_audio_no_comeco():
    d = pathlib.Path(tempfile.mkdtemp())
    origem = d / "user_raw.wav"
    _wav(origem, 5000)

    corte = cortar(origem, [(0, 0, 2000)], d / "segs")

    assert corte.segmentos[0].t_start_ms == 0

"""F3.2 — as métricas do loopback, sobre sinal sintético.

A captura em si precisa de hardware e não entra no pytest. O que entra é a
parte que decide o veredito: se o `thdn_db` não separasse um seno limpo de um
seno com a frequência trocada, a medida 2 diria «limpo» para a saída
distorcida e o bloco 3 decidiria pelo lado errado.
"""

from __future__ import annotations

import numpy as np
import pytest

from tutor.session import loopback as lb


def test_seno_limpo_da_thdn_bem_negativo():
    db, pico, pct = lb.thdn_db(lb.tom(1.5))
    assert db < -40
    assert abs(pico - lb.FREQ_TOM) < 2
    assert pct > 99
    assert db <= lb.LIMIAR_THDN_DB


def test_frequencia_trocada_NAO_passa_por_limpa():
    """O caso real: WASAPI mono devolveu 940 Hz para um seno de 440 Hz."""
    db, pico, pct = lb.thdn_db(lb.tom(1.5, freq=940.0))
    assert abs(pico - 940.0) < 5
    assert pct < 1
    assert db > lb.LIMIAR_THDN_DB


def test_ruido_branco_NAO_passa_por_limpo():
    rng = np.random.default_rng(7)
    db, _, _ = lb.thdn_db(rng.normal(0, 0.3, lb.TAXA).astype(np.float32))
    assert db > lb.LIMIAR_THDN_DB


def test_o_limiar_fica_entre_os_dois_casos_medidos():
    """MME deu -53 dB e WASAPI mono +25 dB em 2026-08-06."""
    assert -53.0 < lb.LIMIAR_THDN_DB < 25.0


def test_trecho_curto_demais_LEVANTA_em_vez_de_devolver_numero():
    with pytest.raises(ValueError):
        lb.thdn_db(np.zeros(64, dtype=np.float32))


def test_a_rampa_existe_e_nao_deixa_degrau_nas_pontas():
    x = lb.tom(0.5)
    assert abs(float(x[0])) < 1e-3 and abs(float(x[-1])) < 1e-3


def test_tom_estereo_tem_os_dois_canais_iguais():
    x = lb.tom(0.2, canais=2)
    assert x.shape[1] == 2
    assert np.array_equal(x[:, 0], x[:, 1])


def test_duracao_acima_do_limiar_mede_o_que_chegou():
    x = np.zeros(lb.TAXA, dtype=np.float32)
    x[1000:1000 + lb.TAXA // 2] = 0.5
    assert lb.duracao_acima_do_limiar(x) == pytest.approx(0.5, abs=1e-3)


def test_silencio_nao_vira_duracao():
    assert lb.duracao_acima_do_limiar(np.zeros(lb.TAXA, dtype=np.float32)) == 0.0


def test_rajadas_separadas_por_vao_longo_sao_DUAS():
    x = np.zeros(3 * lb.TAXA, dtype=np.float32)
    x[:lb.TAXA] = 0.5
    x[2 * lb.TAXA:] = 0.5
    d = lb._rajadas(x)
    assert len(d) == 2
    assert d[0] == pytest.approx(1.0, abs=1e-2)


def test_buraco_curto_NAO_parte_a_rajada_em_duas():
    """O A2DP entrega em pacotes; um quadro fraco no meio não é o fim da fala."""
    x = np.full(lb.TAXA, 0.5, dtype=np.float32)
    x[5000:5200] = 0.0
    assert len(lb._rajadas(x)) == 1


def test_endpoint_inexistente_LEVANTA_com_a_lista_do_que_ha(monkeypatch):
    monkeypatch.setattr(lb, "endpoint_de_loopback", lb.endpoint_de_loopback)
    with pytest.raises(lb.LoopbackIndisponivel):
        lb.endpoint_de_loopback("dispositivo-que-nao-existe-xyz")

"""F3.3 — saída estéreo (PP-2). Nenhum teste aqui precisa de hardware.

O que estes testes protegem é o achado do bloco 2: a distorção da saída era de
CONTAGEM DE CANAIS, e o PortAudio não a denuncia. Um erro nesta área não
aparece como exceção — aparece como a tutora ficando ininteligível numa sessão
que gastou cota e não pode ser refeita.
"""

from __future__ import annotations

import numpy as np
import pytest

from tutor.voice import devices as dv
from tutor.voice import stereo as st


# ------------------------------------------------------- duplicação de canais

def test_mono_vira_estereo_com_os_dois_canais_IGUAIS():
    mono = np.array([1, -2, 3, -4], dtype="<i2").tobytes()
    out = np.frombuffer(st.duplicar_canais(mono), dtype="<i2")
    assert out.tolist() == [1, 1, -2, -2, 3, 3, -4, -4]
    assert (out[0::2] == out[1::2]).all()


def test_dobra_o_numero_de_BYTES():
    mono = np.zeros(160, dtype="<i2").tobytes()
    assert len(st.duplicar_canais(mono)) == 2 * len(mono)


def test_byte_impar_e_DESCARTADO_e_nao_completado_com_zero():
    """Completar com zero deslocaria a fase de meia amostra — chiado, não erro.

    Descartar perde 1/44100 s e mantém o alinhamento. O caso não ocorre na
    prática (os chunks do `BaseOutputTransport` são múltiplos de 4 bytes), e
    está testado porque o modo de falha seria inaudível como defeito e audível
    como ruído.
    """
    out = np.frombuffer(st.duplicar_canais(b"\x01\x00\x02\x00\xff"), dtype="<i2")
    assert out.tolist() == [1, 1, 2, 2]


def test_silencio_continua_silencio():
    assert st.duplicar_canais(b"\x00" * 64) == b"\x00" * 128


def test_um_seno_duplicado_NAO_muda_de_frequencia():
    """O caso real que a medição pegou: WASAPI mono devolveu 903 Hz para 440.

    Se a duplicação estivesse errada — intercalando blocos em vez de amostras,
    por exemplo — o canal esquerdo sozinho não seria mais o seno original. Este
    teste desintercala e confere a fundamental de volta.
    """
    taxa = 44100
    t = np.arange(taxa) / taxa
    mono = (0.3 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2")

    esq = np.frombuffer(st.duplicar_canais(mono.tobytes()), dtype="<i2")[0::2]

    espectro = np.abs(np.fft.rfft(esq.astype(np.float64)))
    pico = np.fft.rfftfreq(len(esq), 1 / taxa)[int(np.argmax(espectro))]
    assert abs(pico - 440.0) < 1.0


# --------------------------------------------- a combinação medida como quebrada

def _dev(host_api: str) -> dv.Device:
    return dv.Device(index=17, name="Kopfhörer (JBL Tune 520BT)",
                     host_api=host_api, sample_rate=44100, channels=2)


def test_WASAPI_em_MONO_e_RECUSADO_antes_de_a_sessao_comecar():
    """+25,6 dB de THD+N, medido. O PortAudio aceita; nós não."""
    with pytest.raises(dv.SaidaInaudivel) as e:
        dv.checar_saida(_dev("Windows WASAPI"), 1)
    # A mensagem tem de carregar o número e a saída, não só a proibição.
    assert "903" in str(e.value)
    assert "MME" in str(e.value)


def test_WASAPI_em_ESTEREO_passa():
    dv.checar_saida(_dev("Windows WASAPI"), 2)


def test_MME_em_MONO_passa_porque_e_o_caminho_das_fases_1_e_2():
    dv.checar_saida(_dev("MME"), 1)


# ------------------------------------------------------------ escolha do transporte

def _params(canais: int):
    from pipecat.transports.local.audio import LocalAudioTransportParams

    return LocalAudioTransportParams(
        audio_in_enabled=False, audio_out_enabled=True,
        audio_out_channels=canais,
    )


def test_estereo_usa_o_transporte_que_duplica():
    t = st.montar_transporte(_params(2))
    assert isinstance(t, st.TransporteComSaidaEstereo)
    assert isinstance(t.output(), st.SaidaEstereo)


def test_mono_usa_o_transporte_DE_FABRICA():
    """Manter o caminho antigo intacto é o que torna a volta ao MME reversível."""
    from pipecat.transports.local.audio import LocalAudioTransport

    t = st.montar_transporte(_params(1))
    assert type(t) is LocalAudioTransport


# -------------------------------------------------------------------- C-F3-6

def test_as_duas_listas_de_preferencia_CONTINUAM_separadas():
    """Elas coincidem hoje no primeiro item, e coincidir não é ser a mesma.

    A de entrada responde "quem abre o microfone a 48 kHz"; a de saída responde
    "quem toca limpo". Já divergiram uma vez (Fases 1 e 2, MME na saída) e o
    C-F3-6 existe para que a divergência volte a ser possível sem refactor.
    """
    assert dv.PREFERENCIA_HOST_API_IN is not dv.PREFERENCIA_HOST_API_OUT
    assert dv.PREFERENCIA_HOST_API_IN != dv.PREFERENCIA_HOST_API_OUT


def test_WASAPI_e_o_primeiro_da_SAIDA_depois_do_PP2():
    assert dv.PREFERENCIA_HOST_API_OUT[0] == "Windows WASAPI"


def test_DirectSound_e_o_ULTIMO_da_saida():
    """No harness do bloco 2 ele não entregou NADA ao endpoint, sem erro."""
    assert dv.PREFERENCIA_HOST_API_OUT[-1] == "Windows DirectSound"

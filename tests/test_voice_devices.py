"""A escolha de host API, que é diferente para entrada e para saída.

Testes de lógica pura: não abrem dispositivo nenhum, então rodam em qualquer
máquina. O que eles guardam é uma decisão tomada com o ouvido (F1.4,
2026-08-05) e que o PortAudio **não reporta** — sob WASAPI o JBL toca mono
distorcido sem levantar erro e com `is_format_supported` devolvendo `True`.
"""

from __future__ import annotations

import tutor.compat  # noqa: F401
from tutor.voice import devices


class _PaFalso:
    """PyAudio de mentira: o mesmo dispositivo em vários host APIs."""

    def __init__(self, apis: list[str], *, entrada: bool):
        self._apis = apis
        self._entrada = entrada

    def get_device_count(self):
        return len(self._apis)

    def get_device_info_by_index(self, i):
        return {
            "name": "Kopfhörer (JBL Tune 520BT)",
            "hostApi": i,
            "defaultSampleRate": 44100.0,
            "maxInputChannels": 2 if self._entrada else 0,
            "maxOutputChannels": 0 if self._entrada else 2,
        }

    def get_host_api_info_by_index(self, i):
        return {"name": self._apis[i]}


def _escolhe(apis: list[str], *, entrada: bool) -> str:
    """Roda só a parte que este teste guarda: qual host API ganha."""
    achados = devices._candidatos(_PaFalso(apis, entrada=entrada), "JBL",
                                  entrada=entrada)
    preferencia = (devices.PREFERENCIA_HOST_API_IN if entrada
                   else devices.PREFERENCIA_HOST_API_OUT)
    return next(api for api in preferencia if api in achados)


TODOS = ["Windows WASAPI", "MME", "Windows DirectSound"]


def test_entrada_prefere_wasapi():
    """É onde o `USB CAMERA` abre a 48 kHz; o `soxr` desce para 16 kHz."""
    assert _escolhe(TODOS, entrada=True) == "Windows WASAPI"


def test_saida_prefere_wasapi_DESDE_O_PP2():
    """Invertido em 2026-08-06, e a razão anterior estava certa no efeito.

    Até o F3.2 este teste afirmava `== "MME"`, porque sob WASAPI o JBL tocava
    distorcido. A causa, medida no bloco 2 capturando de volta no endpoint, era
    a contagem de canais: WASAPI **mono** dá +25,6 dB de THD+N, WASAPI
    **estéreo** dá −72,2 dB e é o mais limpo dos quatro candidatos. Com o PP-2
    aprovado pelo Bruno a saída passou a ser estéreo, e a preferência com ela.

    O que garante que a combinação reprovada não volte por descuido é
    `devices.checar_saida()`, coberto em `tests/test_stereo.py` — não esta
    ordem.
    """
    assert _escolhe(TODOS, entrada=False) == "Windows WASAPI"


def test_as_duas_listas_continuam_DIFERENTES_mesmo_com_o_mesmo_primeiro():
    """C-F3-6. Coincidir no topo não é ser a mesma lista.

    Elas respondem perguntas diferentes — "quem abre o mic a 48 kHz" e "quem
    toca limpo" — e já divergiram por duas fases inteiras. Unificá-las apagaria
    o registro de que a coincidência de hoje é coincidência.
    """
    fora = devices.PREFERENCIA_HOST_API_OUT
    assert devices.PREFERENCIA_HOST_API_IN[0] == "Windows WASAPI"
    assert devices.PREFERENCIA_HOST_API_IN != fora
    assert devices.PREFERENCIA_HOST_API_IN is not fora


def test_saida_cai_para_MME_sem_wasapi():
    """MME continua o segundo, e é o caminho que as Fases 1 e 2 usaram."""
    assert _escolhe(["MME", "Windows DirectSound"], entrada=False) == "MME"


def test_directsound_e_o_ultimo_porque_nao_entregou_NADA_ao_endpoint():
    assert _escolhe(["Windows DirectSound"], entrada=False) == "Windows DirectSound"
    assert devices.PREFERENCIA_HOST_API_OUT[-1] == "Windows DirectSound"

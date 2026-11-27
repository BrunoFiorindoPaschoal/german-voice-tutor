"""F3.0 / V-3 — a fixture de alucinação e a aritmética que a pontua.

A fixture custa o ouvido do Bruno, uma vez, e depois é irreproduzível sem
recomeçar. Então duas coisas precisam de teste antes de ele gastar esse tempo:

1. **Gravar um rótulo não pode corromper o arquivo.** O `v3_label.py` edita o
   YAML por linha, e não por `yaml.dump`, porque o cabeçalho do arquivo é a
   documentação do próprio método (inclusive o aviso do C-9). Um `dump` apagaria
   isso a cada tecla. Editar por linha é frágil de um jeito diferente, e é essa
   fragilidade que os testes daqui cobrem.
2. **A aritmética de precisão/recall tem de estar certa antes de haver dado.**
   Mesma lição da lógica de pontuação do §10, validada com 8 casos sintéticos: a
   hora de descobrir que o denominador está errado é antes, não depois de olhar
   a tabela e achar o número plausível.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _carregar(nome: str):
    """Importa um script de `scripts/` — eles não são pacote."""
    spec = importlib.util.spec_from_file_location(nome, ROOT / "scripts" / f"{nome}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[nome] = mod
    spec.loader.exec_module(mod)
    return mod


score = _carregar("v3_score")


# --------------------------------------------------------------------------- #
# A aritmética
# --------------------------------------------------------------------------- #

def _seg(n: int, c2: str | None = None, c4: str | None = None, **kw) -> dict:
    base = {"seg": n, "rotulo_c2": c2, "rotulo_c4": c4, "duvida": False,
            "_avg_logprob": -0.5, "_pal_s_c4": 1.0, "_pal_s_c2": 1.0,
            "_pal_c4": 3, "_pal_c2": 3, "_dur_s": 3.0,
            "_marcado_pelo_filtro": False, "c2_texto": "x", "c4_texto": "x"}
    base.update(kw)
    return base


def test_precisao_e_recall_batem_com_a_conta_a_mao():
    """Caso montado para dar 2/3 e 2/4 — números que se conferem de cabeça."""
    segs = [
        _seg(1, c2="alucinacao", _avg_logprob=-2.0),   # marcado, é     → VP
        _seg(2, c2="alucinacao", _avg_logprob=-1.5),   # marcado, é     → VP
        _seg(3, c2="fala_real", _avg_logprob=-1.9),    # marcado, não é → FP
        _seg(4, c2="alucinacao", _avg_logprob=-0.2),   # passou,  é     → FN
        _seg(5, c2="alucinacao", _avg_logprob=-0.3),   # passou,  é     → FN
        _seg(6, c2="fala_real", _avg_logprob=-0.1),    # passou,  não é → VN
    ]
    r = score.avaliar(
        segs, lambda s: s["_avg_logprob"] <= -1.21,
        lambda s: score._rot(s, "c2", False))
    assert (r["vp"], r["fp"], r["fn"], r["vn"]) == (2, 1, 2, 1)
    assert r["prec"] == pytest.approx(2 / 3)
    assert r["rec"] == pytest.approx(2 / 4)
    assert r["corta"] == 3


def test_sem_rotulo_sai_do_DENOMINADOR_e_nao_vira_negativo():
    """O erro que faria a precisão parecer melhor do que é.

    Um segmento não rotulado tratado como "não é alucinação" transforma todo
    corte sobre ele num falso positivo — ou, pior, se o filtro não o cortar, num
    verdadeiro negativo de graça. Nos dois casos o número mente. Ele tem de sair
    da conta inteira.
    """
    segs = [
        _seg(1, c2="alucinacao", _avg_logprob=-2.0),
        _seg(2, c2=None, _avg_logprob=-2.0),      # cortado, mas sem rótulo
        _seg(3, c2=None, _avg_logprob=-0.1),      # não cortado, sem rótulo
    ]
    r = score.avaliar(segs, lambda s: s["_avg_logprob"] <= -1.21,
                      lambda s: score._rot(s, "c2", False))
    assert r["n"] == 1, "só o segmento rotulado entra no denominador"
    assert (r["vp"], r["fp"], r["fn"], r["vn"]) == (1, 0, 0, 0)
    assert r["prec"] == 1.0


def test_parcial_muda_de_lado_entre_a_leitura_estrita_e_a_ampla():
    """`parcial` é a classe que decide se o filtro pode ser binário."""
    segs = [_seg(1, c2="parcial", _avg_logprob=-2.0)]
    prever = lambda s: s["_avg_logprob"] <= -1.21          # noqa: E731

    estrita = score.avaliar(segs, prever, lambda s: score._rot(s, "c2", False))
    ampla = score.avaliar(segs, prever, lambda s: score._rot(s, "c2", True))

    assert estrita["fp"] == 1 and estrita["vp"] == 0, "estrita: parcial é fala"
    assert ampla["vp"] == 1 and ampla["fp"] == 0, "ampla: parcial é alucinação"


def test_o_OU_precisa_dos_DOIS_rotulos_para_pontuar():
    """Meio rótulo não decide `contaminado em alguma engine`.

    Se só a C2 está rotulada, o segmento pode ser alucinação da C4 sem ninguém
    saber. Pontuar assim inventaria verdadeiros negativos.
    """
    assert score._ou(_seg(1, c2="fala_real", c4=None), False) is None
    assert score._ou(_seg(2, c2=None, c4="fala_real"), False) is None
    assert score._ou(_seg(3, c2="fala_real", c4="alucinacao"), False) is True
    assert score._ou(_seg(4, c2="fala_real", c4="fala_real"), False) is False


def test_pal_s_da_C2_NAO_serve_para_pegar_alucinacao_da_C2():
    """O achado que obrigou a fixture a ter dois rótulos.

    As alucinações da C2 são CURTAS — `"Vielen Dank."`, `"Körgiere
    Häsitationen."` — então em `pal/s` da C2 elas caem na mesma faixa do silêncio
    e da fala lenta. Este teste fixa o fato: com os números reais do seg13 e do
    seg15, um limiar de `pal/s` sobre a C2 não separa nada.
    """
    seg13 = _seg(13, c2="alucinacao", _pal_s_c2=0.32)   # "Körgiere Häsitationen."
    seg15 = _seg(15, c2="alucinacao", _pal_s_c2=0.83)   # "Schreibe Häsitationen"
    fala = _seg(27, c2="fala_real", _pal_s_c2=0.2)      # fala lenta real

    for limiar in (2.5, 3.0, 5.0):
        r = score.avaliar([seg13, seg15, fala],
                          lambda s, L=limiar: s["_pal_s_c2"] >= L,
                          lambda s: score._rot(s, "c2", False))
        assert r["vp"] == 0, (
            f"a {limiar} pal/s o filtro não pega NENHUMA alucinação da C2 — "
            "é por isso que `pal/s` é pontuado contra a C4")


# --------------------------------------------------------------------------- #
# O arquivo
# --------------------------------------------------------------------------- #

CABECALHO_MINIMO = """\
# Fixture de teste
# C-9: sem esta fixture anotada, nenhuma heurística nova entra.

sessao: 6
gerado_em: "2026-08-06T00:00:00"
commit: "abc1234"
limiar_avg_logprob_vigente: -1.21
n_segmentos: 2
segmentos:

  - seg: 1
    audio: "data/sessions/00006/segments/seg001.wav"
    c2_texto: "eins"
    c4_texto: "eins zwei"
    rotulo_c2: # fala_real | alucinacao | parcial
    rotulo_c4: # fala_real | alucinacao | parcial
    duvida:    # true | false
    nota:      #
    # --- conferência (não olhe antes de rotular) ---
    _dur_s: 3.00
    _pal_c2: 1
    _pal_c4: 2
    _pal_s_c2: 0.33
    _pal_s_c4: 0.67
    _avg_logprob: -0.500
    _marcado_pelo_filtro: false

  - seg: 2
    audio: "data/sessions/00006/segments/seg002.wav"
    c2_texto: "zwei"
    c4_texto: "zwei drei"
    rotulo_c2: # fala_real | alucinacao | parcial
    rotulo_c4: # fala_real | alucinacao | parcial
    duvida:    # true | false
    nota:      #
    # --- conferência (não olhe antes de rotular) ---
    _dur_s: 3.00
    _pal_c2: 1
    _pal_c4: 2
    _pal_s_c2: 0.33
    _pal_s_c4: 0.67
    _avg_logprob: -2.000
    _marcado_pelo_filtro: true
"""


@pytest.fixture()
def arquivo(tmp_path: pathlib.Path) -> pathlib.Path:
    p = tmp_path / "sessao00006.yaml"
    p.write_text(CABECALHO_MINIMO, encoding="utf-8")
    return p


def _fixture_cls():
    """Importa `v3_label` sem `sounddevice`, que exige áudio no host de CI."""
    import types
    for falso in ("sounddevice", "soundfile", "soxr", "msvcrt"):
        sys.modules.setdefault(falso, types.ModuleType(falso))
    sys.modules["msvcrt"].getch = lambda: b"q"
    sys.modules["sounddevice"].query_devices = lambda *a, **k: []
    sys.modules["sounddevice"].query_hostapis = lambda *a, **k: {}
    sys.modules["sounddevice"].play = lambda *a, **k: None
    sys.modules["sounddevice"].wait = lambda *a, **k: None
    sys.modules["sounddevice"].check_output_settings = lambda *a, **k: None
    return _carregar("v3_label").Fixture


def test_gravar_um_rotulo_PRESERVA_o_cabecalho(arquivo):
    """O cabeçalho é a documentação do método, não decoração.

    Ele diz como rotular, e diz para não olhar os campos `_` antes. Um
    `yaml.dump` o apagaria na primeira tecla, e o arquivo versionado chegaria ao
    fechamento da fase sem a instrução que o torna interpretável.
    """
    Fixture = _fixture_cls()
    fx = Fixture(arquivo)
    fx.gravar(1, "alucinacao", "fala_real", duvida=True, nota="eco do prompt")

    texto = arquivo.read_text(encoding="utf-8")
    assert "# Fixture de teste" in texto
    assert "C-9" in texto
    assert 'commit: "abc1234"' in texto


def test_gravar_persiste_NA_HORA_e_por_isso_e_retomavel(arquivo):
    """Sair no meio não pode custar o que já foi ouvido."""
    Fixture = _fixture_cls()
    fx = Fixture(arquivo)
    fx.gravar(1, "alucinacao", "parcial", duvida=False, nota="")

    # Uma instância NOVA, como se o Bruno tivesse fechado o terminal e voltado.
    de_novo = Fixture(arquivo)
    seg1 = de_novo.segmentos[0]
    seg2 = de_novo.segmentos[1]
    assert seg1["rotulo_c2"] == "alucinacao"
    assert seg1["rotulo_c4"] == "parcial"
    assert seg2["rotulo_c2"] is None, "o segmento 2 continua pendente"


def test_gravar_o_segmento_2_NAO_mexe_no_1(arquivo):
    """A edição por linha erra silenciosamente se o mapa de posições escorregar."""
    Fixture = _fixture_cls()
    fx = Fixture(arquivo)
    fx.gravar(1, "fala_real", "fala_real", duvida=False, nota="")
    fx.gravar(2, "alucinacao", "alucinacao", duvida=True, nota="")

    de_novo = Fixture(arquivo)
    s1, s2 = de_novo.segmentos
    assert (s1["rotulo_c2"], s1["rotulo_c4"], s1["duvida"]) == (
        "fala_real", "fala_real", False)
    assert (s2["rotulo_c2"], s2["rotulo_c4"], s2["duvida"]) == (
        "alucinacao", "alucinacao", True)


def test_nota_com_aspas_nao_quebra_o_yaml(arquivo):
    Fixture = _fixture_cls()
    fx = Fixture(arquivo)
    fx.gravar(1, "alucinacao", "fala_real", duvida=False,
              nota='ele disse "Vielen Dank" e nada mais')

    de_novo = Fixture(arquivo)          # relê com yaml.safe_load; quebraria aqui
    assert "Vielen Dank" in de_novo.segmentos[0]["nota"]


# --------------------------------------------------------------------------- #
# A fixture real
# --------------------------------------------------------------------------- #

REAL = ROOT / "baselines" / "asr_hallucination" / "sessao00006.yaml"

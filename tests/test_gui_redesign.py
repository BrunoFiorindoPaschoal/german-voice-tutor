"""Redesign da GUI (2026-10-25), Fase 1: home, memória em abas, histórico.

Mesmo espírito dos outros testes da GUI: contra o banco real, com `n > 0`
quando o banco tem o dado, e o controle negativo de cada afirmação.
"""

from __future__ import annotations

import datetime as dt
import pathlib

import pytest

from tutor.state import db
from tutor.ui import app, dashboard, estilo, read, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BANCO_REAL = RAIZ / "data" / "tutor.db"


@pytest.fixture()
def con():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    c = db.connect(BANCO_REAL)
    c.execute("PRAGMA query_only = ON")
    yield c
    c.close()


@pytest.fixture(autouse=True)
def sem_processo():
    servidor._PROCESSO["popen"] = None
    yield
    servidor._PROCESSO["popen"] = None


# ------------------------------------------------------------------- home
def test_a_home_tem_quatro_kpis_e_o_lancador_dos_tres_modos(con):
    html = servidor._pagina_html("/", con, True, {})
    assert html.count('class="cartao kpi"') == 4
    assert 'action="/sessao/iniciar"' in html
    for formato in ("livre", "dois_blocos", "missao"):
        assert f'value="{formato}"' in html, formato
    # O lançador é da GUI: o arquivo estático não o tem.
    assert 'action="/sessao/iniciar"' not in dashboard.montar(con)


def test_o_lancador_desliga_com_aula_rodando(monkeypatch):
    monkeypatch.setattr(servidor, "estado_do_processo",
                        lambda: {"rodando": True})
    from tutor.ui import app
    html = app.lancador()
    assert html.count(" disabled") == 3
    assert "A lesson is in progress" in html


def test_duracao_e_dias_desde():
    assert dashboard._duracao(439) == "7 min"
    assert dashboard._duracao(45) == "45 s"
    assert dashboard._duracao(5395) == "1 h 29 min"
    hoje = dt.date(2026, 10, 25)
    assert dashboard._ha_quantos_dias("2026-10-25T10:00", hoje) == "hoje"
    assert dashboard._ha_quantos_dias("2026-10-24T10:00", hoje) == "ontem"
    assert dashboard._ha_quantos_dias("2026-10-19T19:15", hoje) == "há 6 dias"
    assert dashboard._ha_quantos_dias(None, hoje) == "—"


def test_as_barras_de_erro_nao_ligam_uma_aula_a_outra():
    svg = dashboard._svg_barras([("s1", 3), ("s2", 0), ("s4", 8)], 8)
    assert "<path" not in svg and "<polyline" not in svg
    assert svg.count("<rect") == 6          # barra + base, por aula
    assert ">8<" in svg and ">0<" not in svg  # zero não ganha rótulo


# -------------------------------------------------------------- histórico
def _avaliada_com_erro(con) -> int:
    sess = [s for s in read.sessoes(con)
            if s["status"] == "evaluated" and s["n_erros"]]
    if not sess:
        pytest.skip("nenhuma sessão avaliada com erro no banco")
    return sess[-1]["id"]


def test_o_historico_mostra_baloes_e_TODOS_os_erros_da_aula(con):
    sid = _avaliada_com_erro(con)
    n = next(s["n_erros"] for s in read.sessoes(con) if s["id"] == sid)
    html = servidor._pagina_html("/historico", con, True,
                                 {"sessao": [str(sid)]})
    assert "balao-aluno" in html and "balao-tutora" in html
    assert html.count("<p>«") == n, "um cartão por error_event"


def test_o_historico_cego_nao_mostra_o_alemao(con):
    sid = _avaliada_com_erro(con)
    erros = read.erros_da_sessao(con, sid, reveal=True)
    html = servidor._pagina_html("/historico", con, False,
                                 {"sessao": [str(sid)]})
    assert read.OCULTO in html
    assert dashboard._e(erros[0]["evidence_de"]) not in html
    # e o link para outra aula leva o `reveal=0` adiante
    assert "reveal=0" in html


def test_transcript_continua_respondendo_como_historico(con):
    html = servidor._pagina_html("/transcript", con, True, {})
    assert "lista-sessoes" in html


def test_avaliar_recusa_aula_que_nao_espera_avaliacao(con):
    from tutor.ui import app
    html = app.painel_de_avaliacao(con, 999_999)
    assert "<button" not in html
    assert "be reviewed" in html


def test_destaque_da_kleine_korrektur():
    t = ('Schön. Kleine Korrektur: „das Projekt&quot; – Singular. '
         'Sag es noch einmal.')
    out = app.destacar_korrektur(t)
    assert out.count('class="korrektur"') == 1
    assert out.endswith("</span> Sag es noch einmal.")
    # sem o rótulo, nada é destacado
    assert "korrektur" not in app.destacar_korrektur("Gut gemacht.")


# ---------------------------------------------------------------- memória
def test_a_memoria_tem_uma_aba_por_nivel_e_as_versoes_anteriores(con):
    ctx = read.memoria(con, reveal=True)
    if not ctx["sessoes"]:
        pytest.skip("nenhuma sessão resumida")
    html = servidor._pagina_html("/memoria", con, True, {})
    assert html.count('class="painel-aba"') == 1 + len(ctx["sessoes"])
    versoes = read.dossie_versoes(con, reveal=True)
    assert html.count("After lesson #") == len(versoes) - 1


def test_as_versoes_do_dossie_saem_cegas_sem_reveal(con):
    v = read.dossie_versoes(con, reveal=False)
    if not v:
        pytest.skip("sem dossiê")
    assert all(x["texto_de"] == read.OCULTO for x in v)


# ------------------------------------------------------------------ estilo
def test_a_fonte_esta_embutida_e_a_licenca_esta_ao_lado():
    css = estilo.css()
    assert "@font-face" in css and "data:font/woff2;base64," in css
    assert (RAIZ / "tutor" / "ui" / "estatico" / "OFL.txt").exists()


def test_o_tema_escuro_vale_pelo_sistema_E_pelo_botao():
    css = estilo.css()
    assert ":root:not([data-tema=claro])" in css
    assert ":root[data-tema=escuro]" in css
    assert "alternarTema" in app.nav("/", True)

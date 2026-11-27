"""Redesign da GUI (2026-10-25), Fase 2: o estado da voz e a tela ao vivo.

O que se prova aqui é a ponte (frame → evento `voz` → tela) e a rota da
memória depois do `fim`. O que NÃO se prova: que numa sessão de voz real os
frames chegam na ordem esperada. Isso só uma aula de verdade mostra.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import pathlib
import re
import threading
import urllib.error
import urllib.request

import pytest
import tutor.compat  # noqa: F401  — antes do Pipecat
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.tests.utils import run_test

from tutor.session import canal as canal_mod
from tutor.state import db
from tutor.ui import app, read, servidor
from tutor.voice import live_backend
from tutor.voice.processors import EstadoDaVoz, VozTap

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BANCO_REAL = RAIZ / "data" / "tutor.db"


class _Coletor:
    def __init__(self):
        self.eventos: list[dict] = []

    def __call__(self, tipo, **campos):
        self.eventos.append({"tipo": tipo, **campos})

    def estados(self):
        return [(e["estado"], e["aluno"]) for e in self.eventos]


# ------------------------------------------------------------------ VozTap
def test_as_duas_pontas_compartilham_UM_estado_e_so_emitem_na_mudanca():
    c = _Coletor()
    voz = EstadoDaVoz(c)
    vad, saida = VozTap(voz, "vad"), VozTap(voz, "saida")

    async def _roda():
        await run_test(vad, frames_to_send=[
            VADUserStartedSpeakingFrame(start_secs=0.2),
            VADUserStoppedSpeakingFrame(stop_secs=0.28)],
            expected_down_frames=[VADUserStartedSpeakingFrame,
                                  VADUserStoppedSpeakingFrame])
        await run_test(saida, frames_to_send=[
            BotStartedSpeakingFrame(), BotStoppedSpeakingFrame(),
            BotStoppedSpeakingFrame()],
            expected_down_frames=[BotStartedSpeakingFrame,
                                  BotStoppedSpeakingFrame,
                                  BotStoppedSpeakingFrame])

    asyncio.run(_roda())
    assert c.estados() == [("ouvindo", True), ("pensando", False),
                           ("falando", False), ("ouvindo", False)]
    assert all(e["tipo"] == "voz" for e in c.eventos)


def test_fala_dele_por_cima_da_dela_nao_tira_o_estado_falando():
    """Barge-in (ou eco): quem decide o fim da fala dela é o BotStopped."""
    c = _Coletor()
    voz = EstadoDaVoz(c)
    voz.mudar("falando", False)
    asyncio.run(run_test(VozTap(voz, "vad"), frames_to_send=[
        VADUserStartedSpeakingFrame(start_secs=0.2),
        VADUserStoppedSpeakingFrame(stop_secs=0.28)]))
    assert c.estados() == [("falando", False), ("falando", True),
                           ("falando", False)]


def test_o_tap_reencaminha_mesmo_com_o_emissor_quebrado():
    def _quebra(*a, **k):
        raise OSError("disco cheio")
    voz = EstadoDaVoz(_quebra)
    asyncio.run(run_test(VozTap(voz, "saida"),
                         frames_to_send=[BotStartedSpeakingFrame()],
                         expected_down_frames=[BotStartedSpeakingFrame]))
    assert voz.atual == ("falando", False)


def test_ponta_desconhecida_e_recusada():
    with pytest.raises(AssertionError):
        VozTap(EstadoDaVoz(None), "meio")


def test_as_pontas_estao_onde_o_frame_de_cada_uma_e_garantido():
    """`voz_vad` logo depois do `vad_tap`; `voz_saida` depois do output."""
    fonte = inspect.getsource(live_backend)
    lista = fonte[fonte.index("pipeline = Pipeline(["):]
    ordem = [m.group(1) for m in re.finditer(
        r"^\s+(\w+(?:\.\w+\(\))?),", lista[:lista.index("])")], re.M)]
    assert ordem.index("voz_vad") == ordem.index("vad_tap") + 1
    assert ordem.index("voz_saida") > ordem.index("transport.output()")


def test_voz_esta_na_lista_fechada_do_canal():
    assert "voz" in canal_mod.TIPOS


# ------------------------------------------------------------------- a tela
def test_a_tela_tem_cabecalho_orb_e_conversa_e_nada_tecnico():
    con = db.connect(BANCO_REAL) if BANCO_REAL.exists() else None
    if con is None:
        pytest.skip("sem banco real")
    try:
        html = app.pagina_aula(con, True, 2)
    finally:
        con.close()
    for id_ in ("h-modo", "h-relogio", "h-conexao", "orb", "orb-txt",
                "conversa", "memoria-fim", "mem-gerando", "mem-txt"):
        assert f'id="{id_}"' in html, id_
    # Pedido do Bruno (2026-10-25): a tabela crua de eventos saiu da tela.
    assert 'id="eventos"' not in html and "subprocess" not in html


def test_o_js_desenha_voz_turno_e_pede_a_memoria_depois_do_fim():
    js = app.JS_AULA
    assert "e.tipo === 'voz'" in js and "pintarVoz(e)" in js
    assert "balaoDoTurno(e)" in js and "balaoAoVivo(e)" in js
    depois_do_fim = js.split("e.tipo === 'fim'")[1][:700]
    assert "src.close()" in depois_do_fim and "esperarMemoria()" in depois_do_fim
    assert "/api/resumo?sessao=" in js
    # o orb nunca inventa estado: sem evento, diz o que sabe (gravada/ao vivo)
    assert "'Recorded lesson'" in js


def test_o_destaque_da_korrektur_e_o_mesmo_no_js_e_no_servidor():
    """O JS recebe texto cru com `esc()` (aspas NÃO viram &quot;)."""
    m = re.search(r"const KORREKTUR = /(.+)/g;", app.JS_AULA)
    padrao_js = re.compile(m.group(1))
    cru = 'Gut. Kleine Korrektur: „das Projekt" – Singular. Sag es noch einmal.'
    escapado = cru.replace('"', "&quot;")
    no_js = padrao_js.search(cru).group(0)
    no_srv = app.KORREKTUR.search(escapado).group(0)
    assert no_js == no_srv.replace("&quot;", '"')
    assert no_js.endswith("Singular.")


# ------------------------------------------------------------ /api/resumo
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


def _resumida(con) -> int:
    for s in reversed(read.sessoes(con)):
        if read.resumo_da_sessao(con, s["id"], reveal=True):
            return s["id"]
    pytest.skip("nenhuma sessão resumida")


def test_resumo_gravado_vem_com_a_linha_e_cego_sem_reveal(con):
    sid = _resumida(con)
    d = servidor.estado_do_resumo(con, sid, reveal=True)
    assert d["gravado"] and not d["gerando"] and d["linha"]
    assert servidor.estado_do_resumo(con, sid, reveal=False)["linha"] == read.OCULTO


def test_sem_processo_e_sem_linha_e_NAO_gravado(con):
    d = servidor.estado_do_resumo(con, 999_999, reveal=True)
    assert d == {**d, "gravado": False, "gerando": False, "linha": None}


def test_processo_vivo_sem_linha_e_gerando(con, monkeypatch):
    monkeypatch.setattr(servidor, "estado_do_processo",
                        lambda: {"rodando": True, "codigo": None})
    monkeypatch.setattr(servidor, "sessao_do_processo", lambda c: 999_999)
    assert servidor.estado_do_resumo(con, 999_999, True)["gerando"] is True
    # processo vivo, mas de OUTRA sessão: esta não está sendo resumida
    assert servidor.estado_do_resumo(con, 999_998, True)["gerando"] is False


def test_a_rota_responde_json_e_recusa_sem_sessao():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/api/resumo?sessao=999999",
                                    timeout=20) as r:
            assert json.loads(r.read())["gravado"] is False
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/api/resumo", timeout=20)
        assert e.value.code == 400
    finally:
        srv.shutdown()
        srv.server_close()

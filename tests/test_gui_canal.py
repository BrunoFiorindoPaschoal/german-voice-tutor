"""Bloco 10 — o canal ao vivo, exercitado por replay. ZERO API, zero áudio.

O caminho inteiro roda aqui: o replay lê a sessão 12 do banco, escreve
`live.jsonl`, o servidor segue o arquivo e empurra por SSE, e o teste lê o
fluxo. Nada disso toca microfone, rede ou chave de API.

### O que estes testes NÃO provam, e está declarado

Que o runner de verdade emite estes eventos nos pontos certos. O replay lê o
banco **depois**; o runner escreve **durante**. Chamar o canal de «testado» sem
essa ressalva seria a mesma família de «tem teste» que não prova que devolve
dado. O que cobre a emissão real é `test_o_runner_liga_o_canal_no_coletor`, que
verifica a ligação — não o comportamento em sessão.
"""

from __future__ import annotations

import json
import pathlib
import threading
import urllib.request

import pytest

from tutor.session import canal as C
from tutor.session import replay
from tutor.state import db
from tutor.ui import servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"



def _ultima_sessao() -> int:
    """A última sessão do banco real — número fixo quebrou no fresh start."""
    if not BANCO_REAL.exists():
        return 0
    c = db.connect(BANCO_REAL)
    try:
        return c.execute("SELECT coalesce(max(id), 0) FROM sessions").fetchone()[0]
    finally:
        c.close()


SESSAO_DE_REPLAY = _ultima_sessao()

precisa_do_banco = pytest.mark.skipif(
    not SESSAO_DE_REPLAY, reason="exige o banco real com sessão")


# ------------------------------------------------------- o canal, sozinho
def test_o_canal_escreve_uma_linha_por_evento(tmp_path):
    c = C.Canal(tmp_path / "live.jsonl")
    c.emitir("inicio", session_id=1)
    c.emitir("turno", quem="user", texto="Hallo")
    lidos = C.ler(tmp_path / "live.jsonl")
    assert [e["tipo"] for e in lidos] == ["inicio", "turno"]
    assert c.resumo()["escritos"] == 2 and c.resumo()["perdidos"] == 0


def test_falhar_no_canal_nao_levanta_E_NAO_SOME(tmp_path):
    """As duas metades importam, e a segunda é o 12º item do placar.

    Não levantar sozinho é `except: pass`, que é como um erro fatal virou
    `logger.warning` e deixou o pipeline vivo com o websocket morto. O que
    torna isto aceitável é a exceção virar NÚMERO, e o número ir para a tela.
    """
    c = C.Canal(tmp_path / "live.jsonl")

    class NaoSerializavel:
        pass

    c.emitir("turno", coisa=NaoSerializavel())     # não levanta
    assert c.n_perdidos == 1
    assert "not JSON serializable" in (c.primeiro_motivo or "") or \
           "TypeError" in (c.primeiro_motivo or "")
    assert c.resumo()["perdidos"] == 1
    c.emitir("turno", texto="ok")
    assert c.resumo() == {"escritos": 1, "perdidos": 1,
                          "primeiro_motivo": c.primeiro_motivo,
                          "arquivo": str(tmp_path / "live.jsonl")}


def test_linha_corrompida_vira_buraco_DECLARADO_e_nao_sumico(tmp_path):
    """Descartar em silêncio faria a tela mostrar um canal plausível e
    incompleto, que é pior que um canal com um buraco visível."""
    arq = tmp_path / "live.jsonl"
    arq.write_text('{"tipo":"turno"}\n{lixo\n{"tipo":"fim"}\n',
                   encoding="utf-8")
    lidos = C.ler(arq)
    assert len(lidos) == 3
    assert lidos[1]["tipo"] == "erro" and lidos[1]["do_leitor"] is True
    assert "linha 2" in lidos[1]["texto"]


def test_o_canal_e_thread_safe(tmp_path):
    """Duas linhas entrelaçadas no meio de um `write` dariam um JSON inválido
    que o leitor descartaria — e o caminho de voz é assíncrono."""
    c = C.Canal(tmp_path / "live.jsonl")
    ts = [threading.Thread(target=lambda i=i: [
        c.emitir("turno", n=i, texto="x" * 200) for _ in range(20)])
        for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    lidos = C.ler(tmp_path / "live.jsonl")
    assert len(lidos) == 160
    assert all(e["tipo"] == "turno" for e in lidos)


# ------------------------------------------------------------------ replay
@precisa_do_banco
def test_o_replay_recusa_sessao_inexistente(tmp_path):
    con = db.connect(tmp_path / "t.db")
    db.migrate(con, MIGR)
    with pytest.raises(ValueError, match="não existe"):
        replay.eventos_de(con, 999)


# ------------------------------------------------------------ SSE ponta a ponta
@precisa_do_banco
def test_o_canal_chega_na_tela_por_SSE(tmp_path, monkeypatch):
    """O caminho inteiro, sem API: replay → arquivo → SSE → cliente."""
    from tutor.config import get_settings
    from tutor.session import persist

    sessoes = tmp_path / "sessions"
    destino = C.caminho_de(persist.session_dir(sessoes, SESSAO_DE_REPLAY))
    con = db.connect(BANCO_REAL)
    replay.reproduzir(con, SESSAO_DE_REPLAY, destino, aceleracao=0)
    con.close()

    monkeypatch.setenv("SESSIONS_DIR", str(sessoes))
    get_settings.cache_clear()
    assert get_settings().sessions_dir == sessoes

    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        url = f"{base}{servidor.ROTA_DO_CANAL}?sessao={SESSAO_DE_REPLAY}"
        eventos = []
        with urllib.request.urlopen(url, timeout=60) as r:
            assert r.headers["Content-Type"].startswith("text/event-stream")
            for linha in r:
                linha = linha.decode("utf-8").strip()
                if linha.startswith("data: "):
                    eventos.append(json.loads(linha[6:]))
    finally:
        srv.shutdown()
        srv.server_close()
        get_settings.cache_clear()

    assert [e for e in eventos if e["tipo"] == "inicio"]
    assert [e for e in eventos if e["tipo"] == "fim"]
    meta = [e for e in eventos if e["tipo"] == "_meta"]
    assert meta and meta[-1]["perdidos"] == 0, (
        "a tela precisa poder dizer quantos perdeu, e não só ficar vazia")


@precisa_do_banco
def test_o_PRIMEIRO_evento_do_fluxo_diz_de_qual_sessao_ele_fala(tmp_path,
                                                                monkeypatch):
    """F6.24, ponta a ponta e por HTTP.

    A rota escolhe `max(id)` do banco, e a sessão só entra no banco quando o
    runner chega em `create_session`. Enquanto isso, «a última sessão» é a
    ANTERIOR — e a tela desenhava o canal gravado dela como se fosse agora.
    O `_canal` vem antes de qualquer evento do arquivo e diz as três coisas:
    qual sessão, qual status, e se há processo lançado por esta GUI.
    """
    from tutor.config import get_settings
    from tutor.session import persist

    sessoes = tmp_path / "sessions"
    destino = C.caminho_de(persist.session_dir(sessoes, SESSAO_DE_REPLAY))
    con = db.connect(BANCO_REAL)
    replay.reproduzir(con, SESSAO_DE_REPLAY, destino, aceleracao=0)
    con.close()

    monkeypatch.setenv("SESSIONS_DIR", str(sessoes))
    get_settings.cache_clear()
    servidor._PROCESSO["popen"] = None      # nada rodando: é o caso do achado

    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        url = f"{base}{servidor.ROTA_DO_CANAL}?sessao={SESSAO_DE_REPLAY}"
        eventos = []
        with urllib.request.urlopen(url, timeout=60) as r:
            for linha in r:
                linha = linha.decode("utf-8").strip()
                if linha.startswith("data: "):
                    eventos.append(json.loads(linha[6:]))
    finally:
        srv.shutdown()
        srv.server_close()
        get_settings.cache_clear()

    assert eventos[0]["tipo"] == "_canal", (
        "a identidade do fluxo tem de vir ANTES do primeiro evento: depois "
        "dele, a tela já desenhou")
    assert eventos[0]["sessao"] == SESSAO_DE_REPLAY
    assert eventos[0]["rodando"] is False
    assert eventos[0]["status"], "sem status, «gravada» e «ao vivo» saem iguais"


@precisa_do_banco
def test_a_tela_de_sessao_diz_que_o_canal_caiu(tmp_path):
    """§5: «não apareceu nada na tela» não é evidência de nada. A tela tem de
    distinguir silêncio de perda — o JS carrega os dois textos."""
    con = db.connect(BANCO_REAL)
    try:
        sid = con.execute("SELECT max(id) FROM v_sessoes").fetchone()[0]
    finally:
        con.close()
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        with urllib.request.urlopen(base + f"/sessao?sessao={sid}",
                                    timeout=30) as r:
            html = r.read().decode("utf-8")
    finally:
        srv.shutdown()
        srv.server_close()
    erro = html.split("src.onerror")[1][:600]
    assert "'Connection lost'" in erro and "Reload the page" in erro
    assert "live updates were" in html and "'Replay'" in html


@precisa_do_banco
def test_a_tela_de_sessao_nasce_REVELADA_e_reveal_0_esconde(tmp_path):
    """2026-10-25: a GUI nasce revelada (pedido do Bruno; o «cego» protegia os
    alvos do Anki). `?reveal=0` continua escondendo."""
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/sessao?reveal=0", timeout=30) as r:
            cego = r.read().decode("utf-8")
        with urllib.request.urlopen(base + "/sessao", timeout=30) as r:
            revelado = r.read().decode("utf-8")
    finally:
        srv.shutdown()
        srv.server_close()
    assert 'data-reveal="0"' in cego
    assert 'data-reveal="1"' in revelado


# --------------------------------------------------- a ligação com o runner
def test_o_runner_liga_o_canal_no_coletor():
    """O canal existe porque alguém o pendurou, e a suíte precisa saber disso.

    Não substitui rodar uma sessão — ver a docstring do módulo. O que ele pega
    é a ligação sumindo numa refatoração.
    """
    import inspect

    from tutor.session import runner
    from tutor.voice import live_backend

    fonte = inspect.getsource(runner.run_session)
    assert "canal.Canal(" in fonte
    assert "canal=canal_vivo.emitir" in fonte
    assert 'canal_vivo.emitir("fim"' in fonte

    fonte_b = inspect.getsource(live_backend)
    assert "canal=config.canal" in fonte_b
    assert 'config.canal("erro"' in fonte_b


def test_o_canal_NAO_entra_na_identidade_do_formato():
    """Se ele entrasse, abrir a GUI tiraria a sessão do braço de tratamento —
    o oposto do que a GUI existe para fazer.

    A legenda entra (C-F5-2) porque o Bruno LÊ o alemão e a tarefa muda; o
    canal ninguém dentro da sessão vê.
    """
    from tutor.session import experimento

    # Comportamental: a identidade do formato é `formato_completo`, e ela não
    # tem entrada nenhuma por onde o canal entrasse. Uma sessão com canal e uma
    # sem saem com a MESMA string, que é a condição para as duas contarem para
    # `dois_blocos/v3`.
    s = experimento.Sessao(session_id=1, formato="dois_blocos", versao=3,
                           braco="tratamento", n_turnos_bruno=40,
                           motivo_excluida=None, mudou=None,
                           legenda_ao_vivo=False)
    assert s.formato_completo == "dois_blocos/v3"
    # F6.18: o sufixo passou a vir de `legenda_estado`, o derivado dos spans,
    # e não do booleano declarado. São duas perguntas — «com o que ela começou»
    # e «o que aconteceu durante» —, e é o que aconteceu que decide se duas
    # sessões podem entrar na mesma média.
    com_legenda = experimento.Sessao(**{**vars(s), "legenda_ao_vivo": True,
                                        "legenda_estado": "on"})
    assert com_legenda.formato_completo == "dois_blocos/v3+legenda", (
        "a legenda TEM de mudar a identidade — ela muda o que a sessão mede")
    meia = experimento.Sessao(**{**vars(s), "legenda_estado": "mista"})
    assert meia.formato_completo == "dois_blocos/v3+legenda_mista", (
        "`mista` não é `on`: legendada metade do tempo não é comparável nem "
        "com uma legendada nem com uma sem legenda")
    # E a incoerência declarada: dizer que teve legenda sem nenhum span é o que
    # `v_legenda_incoerente` acusa, e aqui ela sai como a condição de FATO.
    incoerente = experimento.Sessao(**{**vars(s), "legenda_ao_vivo": True})
    assert incoerente.formato_completo == "dois_blocos/v3"


def test_o_texto_do_turno_no_canal_e_o_TRUNCADO(tmp_path):
    """C-F3-7. `bargein.py` existe porque o texto da tutora interrompida
    chegava INTEIRO ao avaliador. Uma tela que mostrasse a frase inteira quando
    ela foi cortada mostraria fala que não houve."""
    import inspect

    from tutor.voice import processors

    fonte = inspect.getsource(processors.TranscriptCollector.flush_bot)
    assert 'self._ao_canal("turno"' in fonte
    assert "interrompida=cortada" in fonte

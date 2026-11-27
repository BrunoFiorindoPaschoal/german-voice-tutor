"""O fim da sessão pelo botão e pelo Ctrl+C. Sessões 16 e 17.

As duas sessões se perderam do mesmo jeito e a suíte estava verde nas duas
vezes, porque todo teste de encerramento exercitava a **função**
(`encerrar_sessao` manda o sinal? `abort_session` marca o status?) e nenhum
exercitava o **mecanismo**: o que acontece quando o sinal chega enquanto a
thread principal está parada dentro do laço de eventos.

É a mesma forma do botão que não estava na página — peça certa, teste verde, e
não ligada onde importa.
"""

from __future__ import annotations

import asyncio
import signal
import threading

import pytest

from tutor.cli import session as cli_session
from tutor.session import parada


@pytest.fixture(autouse=True)
def _limpo():
    parada.limpar()
    parada.zerar_pedidos()
    yield
    parada.limpar()
    parada.zerar_pedidos()


def test_sem_sessao_registrada_pedir_fim_devolve_False():
    """A janela antes do pipeline. Ali levantar ainda é o certo."""
    assert parada.pedir_fim() is False


def test_pedir_fim_ACORDA_o_laco_parado_no_select():
    """O comportamento que faltava, e é o conserto inteiro em um teste.

    Antes, o handler levantava `KeyboardInterrupt` de dentro do `select()` e a
    exceção subia pela máquina do asyncio sem nunca entrar na corrotina. Aqui a
    thread principal fica parada num `await` de verdade, o pedido chega de
    fora, e a corrotina **retorna normalmente** — que é o que faz o record
    chegar ao banco.
    """
    resultado = {}

    async def sessao_de_mentira():
        encerrada = asyncio.Event()
        parada.registrar(asyncio.get_running_loop(), encerrada)
        try:
            # Parado aqui é onde a sessão de verdade passa 15 minutos.
            await asyncio.wait_for(encerrada.wait(), timeout=5.0)
            resultado["saiu_limpo"] = True
            return "record"
        finally:
            parada.limpar()

    async def principal():
        tarefa = asyncio.create_task(sessao_de_mentira())
        await asyncio.sleep(0.05)          # deixa o registro acontecer
        # De outra thread, como um handler de sinal faria.
        entregue = {}
        t = threading.Thread(target=lambda: entregue.setdefault(
            "ok", parada.pedir_fim()))
        t.start()
        t.join()
        assert entregue["ok"] is True, "o pedido não achou a sessão viva"
        return await tarefa

    assert asyncio.run(principal()) == "record"
    assert resultado["saiu_limpo"] is True


def test_registrar_duas_vezes_LEVANTA_em_vez_de_apagar_a_primeira():
    """Duas sessões no mesmo processo deixariam o botão apontando para a errada."""
    loop = asyncio.new_event_loop()
    try:
        ev = asyncio.Event()
        parada.registrar(loop, ev)
        with pytest.raises(RuntimeError, match="já há uma sessão"):
            parada.registrar(loop, asyncio.Event())
    finally:
        parada.limpar()
        loop.close()


def test_o_pedido_e_CONTADO_mesmo_quando_nao_ha_a_quem_entregar():
    """Quem clicou de novo precisa ver que o clique chegou. Nunca engolir."""
    parada.pedir_fim()
    parada.pedir_fim()
    assert parada.pedidos() == 2


def test_demolicao_NAO_PENDURA_com_task_que_ignora_o_cancelamento(monkeypatch):
    """O travamento das sessões 16 e 17, reproduzido — e com prazo.

    Uma task que engole `CancelledError` faz `asyncio.run` esperar para sempre
    no `_cancel_all_tasks`. Aqui ela é devolvida como **presa**, dentro do
    prazo, para que quem chamou possa sair em vez de ficar.
    """
    monkeypatch.setattr(cli_session, "_PRAZO_DEMOLICAO_S", 0.4)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def teimosa():
        while True:
            try:
                await asyncio.sleep(0.01)
            except asyncio.CancelledError:
                pass          # exatamente o que prendeu o processo da 17

    async def montar():
        loop.create_task(teimosa())
        await asyncio.sleep(0.02)

    try:
        loop.run_until_complete(montar())
        presas = cli_session._demolir(loop)
        assert len(presas) == 1, "a task teimosa tinha de sobrar como presa"
    finally:
        try:
            loop.close()
        except Exception:                                  # noqa: BLE001
            pass


def test_demolicao_fecha_limpo_quando_ninguem_esta_preso():
    """O caminho normal não pode pagar prazo nenhum: nada preso, nada a esperar."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def comportada():
        await asyncio.sleep(0)

    loop.run_until_complete(comportada())
    assert cli_session._demolir(loop) == []
    assert loop.is_closed(), "sem task presa, o laço tem de fechar de verdade"


def test_o_handler_de_sinal_NAO_LEVANTA_quando_ha_sessao_viva():
    """A regressão em uma linha: `raise KeyboardInterrupt` era o defeito.

    O handler roda entre bytecodes na thread principal; durante a sessão essa
    thread está no laço de eventos, e levantar dali não entrega a exceção à
    corrotina. Com sessão viva, ele tem de PEDIR e voltar.
    """
    anterior = signal.getsignal(signal.SIGINT)
    try:
        cli_session._encerramento_por_sinal()
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler)

        loop = asyncio.new_event_loop()
        ev = asyncio.Event()
        parada.registrar(loop, ev)
        try:
            handler(signal.SIGINT, None)      # não pode levantar
        finally:
            parada.limpar()
            loop.close()
    finally:
        signal.signal(signal.SIGINT, anterior)


def test_o_handler_LEVANTA_quando_nao_ha_sessao_viva():
    """Fora da sessão, o `except KeyboardInterrupt` do runner é o tratamento certo."""
    anterior = signal.getsignal(signal.SIGINT)
    try:
        cli_session._encerramento_por_sinal()
        handler = signal.getsignal(signal.SIGINT)
        with pytest.raises(KeyboardInterrupt):
            handler(signal.SIGINT, None)
    finally:
        signal.signal(signal.SIGINT, anterior)


def test_o_backend_NAO_deixa_o_pipecat_roubar_o_SIGINT():
    """`handle_sigint=True` substituía o nosso handler durante o pipeline.

    `pipecat/workers/runner.py:499` chama `signal.signal(SIGINT, ...)` quando
    `handle_sigint` é verdadeiro. Com isso, o gate instalado pela CLI valia
    antes e depois do pipeline — e não durante, que é a janela inteira em que
    alguém aperta Ctrl+C.
    """
    import inspect

    from tutor.voice import live_backend

    fonte = inspect.getsource(live_backend)
    assert "WorkerRunner(handle_sigint=False)" in fonte
    assert "WorkerRunner(handle_sigint=True)" not in fonte


# ----------------------------------------- o que a reconstrução do canal NÃO dá
def test_sessao_reconstruida_do_canal_NAO_E_AVALIAVEL_e_isso_e_declarado():
    """Achado de 2026-08-13, e o limite mais importante da reconstrução.

    Os turnos das sessões 16 e 17 voltaram do `live.jsonl`, mas `vad_segments`
    não: eles vêm do Silero rodando AO VIVO (D-4) e morreram com o processo.
    `evaluator/segments.cortar()` recorta o áudio a partir deles, e sem eles o
    corte é vazio — orçamento de **0 chamadas Groq**, logo nenhum
    `error_event`, nenhum `production_event`, nenhum veredito de gramática, e
    `vivos` não se move.

    Isto está fixado em teste porque a alternativa é alguém abrir a GUI, ver
    «avaliar» oferecido numa sessão que tem 45 turnos na tela, clicar, e receber
    um resultado vazio sem erro nenhum — que é a forma exata do 11º item do
    placar.

    O áudio existe e o Silero roda offline (é o que `session/hesitation.py` já
    faz), então regenerar `vad_segments` das duas é possível. **Não foi feito**:
    segmento do Silero offline não tem a mesma procedência do que rodou ao vivo,
    e essa é decisão do Bruno, não minha.
    """
    import sqlite3

    from tutor.config import get_settings

    con = sqlite3.connect(get_settings().db_path)
    con.execute("PRAGMA query_only = ON")
    try:
        reconstruidas = [r[0] for r in con.execute(
            "SELECT session_id FROM v_procedencia_dos_turnos "
            " WHERE procedencia = 'canal'")]
        if not reconstruidas:
            pytest.skip("nenhuma sessão reconstruída no banco")
        for sid in reconstruidas:
            n = con.execute(
                "SELECT COUNT(*) FROM vad_segments WHERE session_id=?",
                (sid,)).fetchone()[0]
            assert n == 0, (
                f"a sessão {sid} é reconstruída do canal e ganhou "
                f"{n} vad_segments. Ou alguém os regenerou offline — e aí a "
                f"procedência precisa ser declarada —, ou algo os inventou.")
    finally:
        con.close()

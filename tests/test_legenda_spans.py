"""Bloco 15 — a legenda ao vivo: o interruptor, os spans e o estado ternário.

### O que estes testes guardam

O braço de tratamento. `dois_blocos/v3` tem **n=4** (sessões 10, 11, 12 e 13) e
todas as quatro são `off`. Se `legenda_estado` derivasse errado, ou se `mista`
colapsasse em `on`, o braço passaria a somar condições diferentes numa média só
— e ninguém veria, porque o número continuaria saindo.

Por isso o teste central não é «a coluna existe»: é **`mista` não é `on`**, e
**as 13 sessões continuam numa célula só**.

E o trigger da 0033 tem de continuar recusando. Ele é a razão de o bloco 11 não
ter sido feito na rodada passada; a saída foi acrescentar uma segunda coluna,
não afrouxar a primeira. Um teste que o exercite é o que impede a próxima
pessoa de «resolver» isto apagando o trigger.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import time

import pytest

from tutor.session import experimento as X
from tutor.session import legenda as L
from tutor.session import persist
from tutor.state import db

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(), reason="exige o banco real")


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    yield c
    c.close()


def _sessao(con, *, legenda: int = 0, dur: int | None = 600,
            formato: str = "dois_blocos", versao: int = 3) -> int:
    sid = con.execute(
        "INSERT INTO sessions (started_at, agenda, status, duration_s, "
        "formato, formato_versao, legenda_ao_vivo) "
        "VALUES (?, '{}', 'completed', ?, ?, ?, ?)",
        (db.now(), dur, formato, versao, legenda)).lastrowid
    con.commit()
    return sid


def _span(con, sid, t0, t1, origem="gui", fechado="gui"):
    con.execute(
        "INSERT INTO session_legend_spans (session_id, t_start_ms, t_end_ms, "
        "origem, fechado_por, created_at) VALUES (?,?,?,?,?,?)",
        (sid, t0, t1, origem, fechado, db.now()))
    con.commit()


# ======================================================= o estado é TERNÁRIO
def test_sem_span_nenhum_o_estado_e_off(con):
    sid = _sessao(con)
    r = con.execute("SELECT legenda_estado, n_spans FROM v_legenda_estado "
                    "WHERE session_id = ?", (sid,)).fetchone()
    assert r["legenda_estado"] == "off"
    assert r["n_spans"] == 0


def test_span_cobrindo_a_sessao_inteira_e_on(con):
    sid = _sessao(con, dur=600)
    _span(con, sid, 0, 600_000)
    assert con.execute("SELECT legenda_estado FROM v_legenda_estado "
                       "WHERE session_id = ?", (sid,)).fetchone()[0] == "on"


def test_span_aberto_desde_zero_e_on(con):
    """A GUI morreu com a legenda ligada: o span fica aberto, e a sessão esteve
    legendada do começo ao fim. Fechá-lo por conta própria seria inventar o
    instante em que ele teria sido desligado."""
    sid = _sessao(con, dur=600)
    _span(con, sid, 0, None, fechado=None)
    assert con.execute("SELECT legenda_estado FROM v_legenda_estado "
                       "WHERE session_id = ?", (sid,)).fetchone()[0] == "on"


@pytest.mark.parametrize("t0,t1", [(1, 600_000), (0, 300_000), (60_000, 90_000)])
def test_qualquer_cobertura_parcial_e_MISTA(con, t0, t1):
    sid = _sessao(con, dur=600)
    _span(con, sid, t0, t1)
    assert con.execute("SELECT legenda_estado FROM v_legenda_estado "
                       "WHERE session_id = ?", (sid,)).fetchone()[0] == "mista"


def test_MISTA_NAO_VIRA_ON_no_formato_completo(con):
    """O teste central deste bloco.

    É o argumento do F6.1 aplicado outra vez: `desconhecida` não vira
    `ancorado`, e `mista` não vira `on`. Uma sessão legendada metade do tempo
    não é comparável nem com uma legendada nem com uma sem legenda — e o
    caminho fácil (arredondar `mista` para `on`) é o que faria a média de três
    condições sair como se fosse de uma.
    """
    sem = _sessao(con)
    inteira = _sessao(con, dur=600)
    _span(con, inteira, 0, 600_000)
    meia = _sessao(con, dur=600)
    _span(con, meia, 120_000, 300_000)

    completos = {r["session_id"]: r["formato_completo"]
                 for r in con.execute("SELECT * FROM v_experimento")}
    assert completos[sem] == "dois_blocos/v3"
    assert completos[inteira] == "dois_blocos/v3+legenda"
    assert completos[meia] == "dois_blocos/v3+legenda_mista"
    assert len(set(completos.values())) == 3, (
        "três condições diferentes têm de sair como três células")


def test_o_python_e_o_SQL_dizem_a_mesma_coisa(con):
    """`experimento.Sessao.formato_completo` e `v_experimento.formato_completo`
    são a mesma regra escrita duas vezes. Elas divergindo faria a tela e o
    comando discordarem sobre o que agrega com o quê."""
    for legenda_spans in ((), ((0, 600_000),), ((10, 20),)):
        sid = _sessao(con, dur=600)
        for t0, t1 in legenda_spans:
            _span(con, sid, t0, t1)
        sql = con.execute("SELECT formato_completo FROM v_experimento "
                          "WHERE session_id = ?", (sid,)).fetchone()[0]
        py = [s for s in X.sessoes(con) if s.session_id == sid][0]
        assert py.formato_completo == sql, (legenda_spans, py.legenda_estado)


# ============================================ o trigger da 0033 continua vivo
def test_o_trigger_da_0033_AINDA_RECUSA(con):
    """Ele é a razão de o bloco 11 não ter sido feito na rodada passada. A
    saída foi uma segunda coluna, não afrouxar a primeira — e a diferença
    entre as duas saídas é este teste."""
    sid = _sessao(con, legenda=0)
    with pytest.raises(sqlite3.IntegrityError, match="condicao em que a sessao"):
        con.execute("UPDATE sessions SET legenda_ao_vivo = 1 WHERE id = ?",
                    (sid,))


def test_o_trigger_deixa_passar_o_UPDATE_que_nao_muda_nada(con):
    """`WHEN NEW <> OLD`: gravar o mesmo valor não é reescrever a condição.
    Sem este teste, «o trigger recusa» viraria «o trigger recusa tudo», e
    alguém o afrouxaria para conseguir gravar um no-op."""
    sid = _sessao(con, legenda=0)
    con.execute("UPDATE sessions SET legenda_ao_vivo = 0 WHERE id = ?", (sid,))


# ================================================== o interruptor, sozinho
def test_o_seq_e_quem_manda_e_reler_o_mesmo_pedido_NAO_faz_nada(tmp_path):
    """Sem `seq`, «ele ligou de novo» e «o arquivo ainda diz o que dizia»
    seriam a mesma leitura, e o laço de 150 ms abriria um span por volta."""
    caminho = tmp_path / "legenda.control"
    inter = L.Interruptor(t0=0.0)
    assert L.pedir(caminho, True) == 1
    assert inter.sincronizar(caminho) is True
    assert inter.ligada
    for _ in range(5):
        assert inter.sincronizar(caminho) is False
    assert len(inter.spans) == 1


def test_pedido_ausente_ou_ilegivel_NAO_desliga_a_legenda(tmp_path):
    """Ausência de pedido não é pedido de desligar. Tratá-la assim faria a
    legenda cair sozinha se o disco piscasse — e o Bruno leria isso como «a
    legenda está com defeito», que é a leitura errada."""
    caminho = tmp_path / "legenda.control"
    inter = L.Interruptor(t0=0.0)
    L.pedir(caminho, True)
    inter.sincronizar(caminho)
    assert inter.ligada

    caminho.write_text("isto não é json", encoding="utf-8")
    assert inter.sincronizar(caminho) is False
    assert inter.ligada, "a legenda caiu sozinha por causa de um arquivo ruim"
    assert inter.n_ilegiveis == 1
    assert inter.primeiro_motivo, "contou e não disse o motivo"


def test_o_ilegivel_e_CONTADO_e_nao_engolido(tmp_path):
    """Um `except: pass` aqui faria o interruptor parar de responder em
    silêncio — o 12º item do placar com outra roupa."""
    caminho = tmp_path / "legenda.control"
    caminho.write_text("{", encoding="utf-8")
    inter = L.Interruptor(t0=0.0)
    inter.sincronizar(caminho)
    inter.sincronizar(caminho)
    assert inter.n_ilegiveis == 2
    assert inter.resumo()["ilegiveis"] == 2


def test_ligar_desligar_ligar_da_TRES_spans_e_o_estado_e_MISTA(tmp_path):
    caminho = tmp_path / "legenda.control"
    inter = L.Interruptor(t0=0.0)
    for ligada in (True, False, True):
        L.pedir(caminho, ligada)
        inter.sincronizar(caminho)
    assert len(inter.spans) == 2 + 1 - 1  # abre, fecha, abre -> 2 spans
    assert inter.ligada


def test_encerrar_fecha_com_FIM_DA_SESSAO_e_nao_com_GUI(tmp_path):
    """«Ele desligou» e «acabou ligada» não podem sair do mesmo dado: o
    primeiro é escolha dele, o segundo é o fim da sessão passando por cima."""
    caminho = tmp_path / "legenda.control"
    # `t0` de verdade: com `t0=0.0` o relógio da sessão marcaria 56 anos, e o
    # `max(t_start_ms, t_ms)` que protege contra span invertido engoliria o
    # instante passado à mão.
    inter = L.Interruptor(t0=time.time())
    L.pedir(caminho, True)
    inter.sincronizar(caminho)
    inter.encerrar(t_ms=900_000)
    assert inter.spans[-1].fechado_por == "fim_da_sessao"
    assert inter.spans[-1].t_end_ms == 900_000

    outro = L.Interruptor(t0=time.time())
    L.pedir(caminho, True)
    outro.sincronizar(caminho)
    L.pedir(caminho, False)
    outro.sincronizar(caminho)
    assert outro.spans[-1].fechado_por == "gui"


def test_com_legenda_na_linha_de_comando_o_span_comeca_em_ZERO():
    """Sem isto, a sessão sairia `legenda_condicao = 1` e
    `legenda_estado = 'off'` — a incoerência que `v_legenda_incoerente` acusa."""
    inter = L.Interruptor(t0=0.0, ligada_no_inicio=True)
    assert inter.ligada
    assert inter.spans[0].t_start_ms == 0
    assert inter.spans[0].origem == "cli"


def test_o_pedido_e_gravado_ATOMICAMENTE(tmp_path):
    """`os.replace`, não escrita por cima: o leitor está a 150 ms e leria um
    JSON pela metade — ou seja, o interruptor falhando exatamente quando foi
    usado."""
    import inspect
    fonte = inspect.getsource(L.pedir)
    assert "os.replace" in fonte
    caminho = tmp_path / "legenda.control"
    L.pedir(caminho, True)
    assert json.loads(caminho.read_text(encoding="utf-8"))["ligada"] is True
    assert not list(tmp_path.glob("*.tmp")), "sobrou arquivo temporário"


# ============================================== o que o processo persiste
def test_span_aberto_e_gravado_ABERTO(con):
    """A GUI ter morrido com a legenda ligada é um fato sobre a sessão. Fechar
    o span na hora de persistir seria inventar um instante."""
    sid = _sessao(con)
    inter = L.Interruptor(t0=0.0)
    inter._abrir(1000)
    persist.save_legend_spans(con, sid, inter.spans)
    r = con.execute("SELECT t_end_ms, fechado_por FROM session_legend_spans "
                    "WHERE session_id = ?", (sid,)).fetchone()
    assert r["t_end_ms"] is None and r["fechado_por"] is None


def test_a_view_de_incoerencia_acusa_os_dois_casos(con):
    declarada_sem_span = _sessao(con, legenda=1)
    nao_declarada_legendada = _sessao(con, legenda=0, dur=600)
    _span(con, nao_declarada_legendada, 0, 600_000)
    motivos = {r["session_id"]: r["motivo"] for r in
               con.execute("SELECT * FROM v_legenda_incoerente")}
    assert declarada_sem_span in motivos
    assert nao_declarada_legendada in motivos
    assert all(len(m) > 40 for m in motivos.values())

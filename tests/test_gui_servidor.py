"""Bloco 7 — o servidor da GUI, exercitado de verdade.

### A regra que estes testes seguem

O 11º item do placar de falha silenciosa é uma view que devolvia zero linhas
**sem erro, com dez testes verdes**, porque os dez olhavam nome de coluna. Nome
de rota também não é dado. Por isso:

- cada rota de `ROTAS_DE_DADOS` é **requisitada por HTTP de verdade**, contra o
  **banco real**, e o teste exige conteúdo — não `200`;
- o teste itera o dicionário, não uma lista escrita à mão. Rota acrescentada
  sem cobertura é impossível por construção, que é a diferença entre este
  arquivo e os dez que passaram verdes.

Os testes que precisam do banco real são pulados quando ele não existe (clone
novo, CI). Isso é declarado com `skip`, nunca com um `assert True`.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import threading
import urllib.error
import urllib.request

import pytest

from tutor.state import db
from tutor.ui import read, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(),
    reason="exige o banco real: o ponto do teste é que a rota devolva DADO")


@pytest.fixture()
def servidor_real():
    """Servidor de verdade, porta efêmera, contra o banco real.

    Porta efêmera porque a suíte não pode brigar com uma GUI que o Bruno tenha
    aberta na 8765 — e um teste que falha por porta ocupada é um teste que
    ensina a ignorá-lo.
    """
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://{servidor.HOST}:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


def _get(base: str, caminho: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(base + caminho, timeout=20) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


# ------------------------------------------------------- as rotas devolvem DADO
@precisa_do_banco
@pytest.mark.parametrize("rota", sorted(servidor.ROTAS_DE_DADOS))
def test_toda_rota_de_dados_devolve_conteudo_contra_o_banco_real(
        servidor_real, rota):
    codigo, corpo = _get(servidor_real, rota)
    assert codigo == 200, corpo
    dado = json.loads(corpo)
    assert dado, (
        f"{rota} respondeu 200 com corpo vazio. Isto é o 11º item do placar: "
        f"«não deu erro» não é evidência de que devolveu dado.")
    if isinstance(dado, list):
        assert len(dado) > 0
    else:
        # Objeto: pelo menos uma chave com valor não vazio. Um dicionário de
        # chaves todas nulas passaria no `assert dado` acima e não é dado.
        assert any(v not in (None, [], {}, "") for v in dado.values()), dado


@precisa_do_banco
def test_a_ancoragem_nunca_sai_sem_as_tres_procedencias(servidor_real):
    _, corpo = _get(servidor_real, "/api/ancoragem")
    d = json.loads(corpo)
    assert d["erros"], "sem linhas de ancoragem"
    for l in d["erros"]:
        for chave in ("n_ancorado", "n_acima", "n_desconhecida"):
            assert chave in l
    assert d["recall_do_gate"] == 0.44
    assert d["corte_pal_s"] == 3.0


# ------------------------------------------------------------------- páginas
@precisa_do_banco
def test_as_tres_paginas_respondem(servidor_real):
    for caminho in ("/", "/perfil", "/sessao"):
        codigo, corpo = _get(servidor_real, caminho)
        assert codigo == 200, (caminho, corpo[:300])
        assert "<html" in corpo.lower()


@precisa_do_banco
def test_a_pagina_nasce_REVELADA_e_reveal_0_esconde(servidor_real):
    """2026-10-25: a GUI nasce revelada (o «cego» do C-F4-4 protegia a coorte
    do Anki, que saiu). Esconder continua a um clique, e as duas saem
    diferentes. O dashboard ESTÁTICO segue cego por default."""
    _, cego = _get(servidor_real, "/?reveal=0")
    assert "German hidden" in cego and "Show German" in cego
    _, revelado = _get(servidor_real, "/")
    assert "German hidden" not in revelado and "Hide German" in revelado


@precisa_do_banco
def test_rota_desconhecida_diz_o_que_aconteceu(servidor_real):
    """O nono item do placar é silêncio de interface. Um 404 sem corpo faria
    quem clicasse achar que a GUI morreu."""
    codigo, corpo = _get(servidor_real, "/nao-existe")
    assert codigo == 404
    assert "Page not found" in corpo


# ----------------------------------------------------- a GUI não escreve nada
def test_a_conexao_do_servidor_e_SOMENTE_LEITURA(tmp_path):
    """`query_only` como PRAGMA, não como comentário.

    O teste escreve pela conexão de sempre (para provar que o banco aceita) e
    depois tenta pela conexão do servidor. Sem o primeiro passo, um banco
    quebrado por outro motivo faria este teste passar por engano.
    """
    caminho = tmp_path / "t.db"
    con = db.connect(caminho)
    db.migrate(con, MIGR)
    con.execute("INSERT INTO profile (key, value, updated_at) VALUES "
                "('teste', 'x', ?)", (db.now(),))
    con.commit()
    con.close()

    h = servidor._Handler.__new__(servidor._Handler)
    h.db_path = caminho
    ro = h._con()
    assert ro.execute("SELECT count(*) FROM profile").fetchone()[0] == 1
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        ro.execute("INSERT INTO profile (key, value, updated_at) VALUES "
                   "('outro', 'y', ?)", (db.now(),))
    ro.close()


def test_o_servidor_escuta_so_no_laco_local():
    """`0.0.0.0` exporia o dashboard revelado para a rede. A constante é
    verificada aqui porque um `HOST` mudado por engano não quebra nada mais."""
    assert servidor.HOST == "127.0.0.1"
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()


# ------------------------------------------------------- o que NÃO foi feito
def test_nao_existe_rota_para_eixo_sem_uso():
    """§D: não se constrói tela para eixo sem uso.

    `memoria_promocao` tem denominador estruturalmente zero —
    `registrar_pergunta()` não tem chamador, de propósito. Uma rota para ela
    devolveria `[]` para sempre, e a saída seria afrouxar o teste de `n > 0`
    acima, que é o teste que este arquivo existe para ter.
    """
    assert not any("promocao" in r for r in servidor.ROTAS_DE_DADOS)


@precisa_do_banco
def test_o_dashboard_de_terminal_continua_funcionando():
    """§E: perguntar antes de quebrar código entregue. A GUI não substitui o
    `tutor dashboard`; ela chama a MESMA função de montagem."""
    from tutor.ui import dashboard
    con = db.connect(BANCO_REAL)
    html = dashboard.montar(con)
    assert "<html" in html.lower()
    assert len(read.eixos(con)) > 0
    con.close()

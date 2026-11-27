"""Bloco 9 — o dashboard técnico.

Até 2026-10-25 a home da GUI era o mesmo HTML do `tutor dashboard`. O Bruno
pediu a GUI sem termos técnicos: as métricas (ancoragem, quota, eixos) ficam
SÓ no relatório estático, em português, e estes testes passaram a exercê-lo.
A GUI tem de não as carregar — `test_a_home_da_GUI_NAO_carrega_o_relatorio`.
"""

from __future__ import annotations

import pathlib
import re
import threading
import urllib.error
import urllib.request

import pytest

from tutor.state import db
from tutor.ui import dashboard, read, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(), reason="exige o banco real")


@pytest.fixture()
def gui_real():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://{servidor.HOST}:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


def _estatico() -> str:
    con = db.connect(BANCO_REAL)
    try:
        return dashboard.montar(con)
    finally:
        con.close()


def _get(base: str, caminho: str) -> str:
    with urllib.request.urlopen(base + caminho, timeout=30) as r:
        return r.read().decode("utf-8")


# ------------------------------------------------- não há segunda renderização
@precisa_do_banco
def test_a_home_da_GUI_NAO_carrega_o_relatorio(gui_real):
    """O relatório técnico mora no `tutor dashboard`; a GUI é do aluno."""
    da_gui = _get(gui_real, "/")
    estatico = _estatico()
    secoes = re.findall(r"<h2>(.*?)</h2>", estatico)
    assert secoes, "nenhuma seção — o teste não testaria nada"
    for h2 in secoes:
        assert f"<h2>{h2}</h2>" not in da_gui, h2


def test_o_caminho_estatico_nao_ganhou_barra_de_navegacao(tmp_path):
    """`nav` existe para a GUI, e o arquivo de `reports/` continua sem ele:
    link para `/perfil` num HTML aberto do disco não leva a lugar nenhum, e
    link morto numa tela é irmão de «tem teste» que não prova nada."""
    con = db.connect(tmp_path / "t.db")
    db.migrate(con, MIGR)
    html = dashboard.montar(con)
    assert 'href="/perfil"' not in html
    assert 'href="/perfil?reveal=1"' not in html


@precisa_do_banco
def test_a_gui_liga_as_tres_paginas(gui_real):
    for caminho in ("/", "/perfil", "/sessao"):
        html = _get(gui_real, caminho)
        for destino in ("/perfil", "/sessao"):
            assert f'href="{destino}' in html or f"<b>{destino[1:]}" in html, (
                f"{caminho} não liga para {destino}")


# ------------------------------------------------------- os números do §4
@precisa_do_banco
def test_a_ancoragem_traz_as_TRES_procedencias_e_os_numeros_escritos():
    """§4: os três estados, o «N de M» e o recall de 44 % escritos.

    O «N de M» sai do banco e não é constante literal: o enunciado desta
    rodada dizia «56 de 77», que era verdade de manhã e virou 73 de 98 quando
    a sessão 12 foi avaliada na mesma noite. Copiar o número para dentro do
    HTML seria fazê-lo envelhecer antes de o bloco fechar.
    """
    html = _estatico()
    assert "Ancoragem em pal/s" in html
    for estado in ("ancorado", "acima do corte", "desconhecida"):
        assert estado in html
    assert "44 %" in html
    assert "PISO, não garantia" in html

    con = db.connect(BANCO_REAL)
    linhas = read.erros_ancorados(con)
    con.close()
    total = sum(l["n_total"] or 0 for l in linhas)
    acima = sum(l["n_acima"] or 0 for l in linhas)
    assert f"{acima} dos {total}" in html, (
        "o número da tela não é o número do banco")


@precisa_do_banco
def test_o_numero_da_ancoragem_nao_esta_hardcoded():
    """O controle do teste acima: se `56 de 77` estivesse escrito no módulo,
    o teste passaria pelo motivo errado no dia em que o banco batesse."""
    fonte = (RAIZ / "tutor" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    corpo = fonte.split("def _sec_ancoragem", 1)[1].split("\ndef ", 1)[0]
    for literal in ("56 dos 77", "56 de 77", "73 dos 98", "73 de 98"):
        assert literal not in corpo, f"`{literal}` hardcoded na seção"


# ------------------------------------------------------------------- C-F4-3
@precisa_do_banco
def test_sem_legenda_o_relatorio_NAO_renderiza(tmp_path):
    """A tela não pode ser mais permissiva que o comando.

    Sobre uma **cópia** do banco real, e não sobre um banco vazio: a exceção
    só pode disparar onde há número para renderizar, e num banco recém-migrado
    as seções saem vazias sem chegar ao `_cartao`. A primeira versão deste
    teste passava por esse motivo errado, dizendo que a GUI era permissiva
    quando ela nem tinha sido exercitada.

    Duas coisas foram aprendidas sabotando: `metric_axes` tem CHECK que
    **impede** anular legenda obrigatória (exige 40 caracteres) — guarda mais
    forte do que eu supunha —, então a sabotagem possível é apagar a linha,
    que é o estado em que o eixo estaria se ninguém a tivesse escrito.
    """
    caminho = tmp_path / "copia.db"
    origem = db.connect(BANCO_REAL)
    destino = db.connect(caminho)
    origem.backup(destino)          # nunca escrever no banco real
    origem.close()

    obrigatorios = sorted(read.exigem_legenda(destino))
    assert obrigatorios, "nenhum eixo obrigatório — o teste não testaria nada"
    destino.execute(
        "DELETE FROM metric_axes WHERE axis IN "
        f"({','.join('?' * len(obrigatorios))})", obrigatorios)
    destino.commit()
    destino.close()

    con = db.connect(caminho)
    try:
        with pytest.raises(dashboard.LegendaAusente):
            dashboard.montar(con)
    finally:
        con.close()


# --------------------------------------------------------- §D: eixo sem uso
@precisa_do_banco
# ============================================== bloco 16 — a primeira dobra
@precisa_do_banco
def test_a_primeira_dobra_tem_no_maximo_SEIS_numeros():
    """«Uma coisa por tela» virou contagem. Sem um teto, a primeira dobra vira
    a lista de tudo outra vez — que é o que ela substituiu."""
    dobra = _estatico().split("<h2>Métrica-mestre</h2>")[0]
    assert dobra.count('class="num') <= 6, dobra.count('class="num')


@precisa_do_banco
def test_o_detalhe_fica_atras_de_um_clique():
    """Detalhe atrás de um clique, e o `<h2>` continua sendo `<h2>`: é por ele
    que o teste de «uma montagem só» compara as duas telas."""
    html = _estatico()
    assert html.count("<details>") >= len(dashboard.SECOES) - dashboard._ABERTAS
    assert "<h2>Ancoragem em pal/s</h2>" in html


@precisa_do_banco
def test_o_drill_sem_piso_sai_SEM_veredito_na_dobra():
    """F6.3: em `grammatik` o piso é NULL e a quota sai como número, sem
    veredito. Inventar 30 % ou 40 % seria fabricar critério — e na primeira
    dobra, onde ninguém lê a legenda inteira, o risco é maior."""
    dobra = _estatico().split("<h2>Métrica-mestre</h2>")[0]
    con = db.connect(BANCO_REAL)
    sess = read.sessoes(con)
    linhas = [q for q in read.quota(con, sess[-1]["id"]) if q["pct"] is not None]
    con.close()
    if not linhas:
        pytest.skip("a última sessão não tem quota medida contra marca")
    pior = min(linhas, key=lambda q: q["pct"])
    if pior["piso_pct"] is None:
        assert "NÃO CALIBRADO" in dobra
    else:
        assert "piso" in dobra

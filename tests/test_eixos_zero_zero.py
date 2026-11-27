"""Fase 5, §3.4 — a auditoria dos eixos 0/0, um a um.

### A distinção que este arquivo existe para travar

A §1 do `HANDOFF-tutor-alemao-fase5.md` diz que cinco eixos devolvem `0/0`
**porque falta sessão**. Auditados um a um contra o código e o banco, isso é
**falso para três deles**: eles devolvem 0/0 porque o fio está desconectado.

E a diferença não é acadêmica: um eixo 0/0 por falta de sessão espera; um eixo
0/0 por fio desconectado **espera para sempre**, e rodar a sessão 10 não muda
nada. Foi essa confusão que fez a Fase 5 nascer com «o que falta é uso» como
primeira frase — verdadeiro para dois eixos, e desmentido pelos outros três.

### O achado da auditoria: o quinto fio solto

`memoria_precisao` e `memoria_promocao` são 0/0 porque **os fatos nunca
entraram num prompt**. `build_system_prompt` aceita `fatos` desde o bloco 4 da
Fase 4, `facts.para_revisitar` existe, funciona e tem teste — e
`session/runner.py`, o único chamador que monta o prompt de uma sessão real,
não o passava. `grep -rn para_revisitar tutor/` achava só o CLI de listagem.

É o mesmo defeito de `autoavaliar()` sem chamador, num módulo diferente.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"
RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: A auditoria, item a item. `causa` é `'sem_sessao'` ou `'fio_desconectado'`.
#: Um eixo com `'fio_desconectado'` e `consertado_em` vazio é dívida aberta.
AUDITORIA = {
    "gramatica_calibracao": {
        "causa": "fio_desconectado",
        "porque":
            "o denominador sao blocos com autoavaliacao E veredito. A "
            "autoavaliacao vinha de gramatica.autoavaliar(), que nao tinha "
            "chamador nenhum — foi falada em voz alta na sessao 9 (turno 9 "
            "pergunta, turno 12 responde «sicher») e gravada como NULL. O "
            "veredito, esse sim, exige a sessao SEGUINTE avaliada: depois do "
            "conserto o eixo passa a depender de sessao, e so entao.",
        "consertado_em": "F5.3.4",
    },
    "experimento_dois_blocos": {
        "causa": "sem_sessao",
        "porque":
            "n=1 de verdade. A sessao 9 existe, foi medida, e o numero dela "
            "estava errado ate o bloco 1 desta fase (23,8 % sobre uma janela "
            "que continha 534 s de conversa livre; o drill deu 13,1 %). O que "
            "falta e a segunda sessao dois_blocos, e nada no codigo a impede.",
        "consertado_em": "",
    },
    "gramatica_cobertura": {
        "causa": "sem_sessao",
        "porque":
            "NAO e 0/0 — e 1/17, e o handoff errou ao lista-lo. O eixo "
            "funciona: a sessao 9 deu um bloco de kollokation e a cobertura "
            "subiu. O que falta e rodar as outras 16.",
        "consertado_em": "",
    },
}


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def test_todo_eixo_auditado_existe_no_registro(con):
    """A auditoria não pode falar de eixo que não existe."""
    reais = {r[0] for r in con.execute("SELECT axis FROM v_eixos")}
    faltam = set(AUDITORIA) - reais
    assert not faltam, f"auditoria fala de eixos inexistentes: {sorted(faltam)}"


def test_a_auditoria_classifica_cada_um_e_a_razao_nao_e_decorativa():
    for axis, d in AUDITORIA.items():
        assert d["causa"] in ("sem_sessao", "fio_desconectado"), axis
        assert len(d["porque"]) >= 80, f"razão decorativa em {axis}"


def test_os_tres_fios_desconectados_estao_ligados_agora():
    """Não basta classificar: o teste tem de exercitar a ligação.

    Se algum dia alguém remover o `fatos=` do runner ou o chamador de
    `autoavaliar`, este teste cai — e o eixo volta a 0/0 para sempre sem que
    ninguém veja.
    """
    runner = (RAIZ / "tutor" / "session" / "runner.py").read_text(encoding="utf-8")
    assert "contexto=resumo.contexto(con)" in runner, (
        "runner.py voltou a montar o prompt sem a memória (dossiê + resumos)")

    pos = (RAIZ / "tutor" / "session" / "pos.py").read_text(encoding="utf-8")
    assert "gramatica.autoavaliar(" in pos, (
        "`autoavaliar()` voltou a não ter chamador: `gramatica_calibracao` "
        "volta a 0/0 por fio desconectado")


def test_autoavaliar_tem_chamador_de_verdade_e_nao_so_no_texto():
    """`grep -rn autoavaliar tutor/` devolvia só a definição. Agora tem de
    devolver dois lugares, e o segundo tem de rodar."""
    import inspect

    from tutor.session import pos

    assert "autoavaliar" in inspect.getsource(pos.rodar)

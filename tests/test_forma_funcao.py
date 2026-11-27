"""Fase 7, bloco 8 — o eixo forma × função sobre `error_events.severity`."""

from __future__ import annotations

import pathlib

import pytest

from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid=1):
    c.execute(
        """INSERT INTO sessions (id, started_at, agenda, status, formato,
                                 formato_versao)
           VALUES (?, 'x', '{}', 'evaluated', 'livre', 1)""", (sid,))
    c.commit()


def _erro(c, sid, category, severity, evidence="x"):
    c.execute(
        """INSERT INTO error_events (session_id, category, evidence_de,
               severity, confidence_tier, engines_agree, created_at)
           VALUES (?,?,?,?,'alta',1,'x')""",
        (sid, category, evidence, severity))
    c.commit()


def test_impede_compreensao_vira_funcao(con):
    _sessao(con)
    _erro(con, 1, "genus", "impede_compreensao")
    r = con.execute("SELECT eixo FROM v_forma_funcao WHERE session_id=1").fetchone()
    assert r["eixo"] == "funcao"


def test_marca_estrangeiro_e_registro_viram_forma(con):
    _sessao(con)
    _erro(con, 1, "genus", "marca_estrangeiro", "a")
    _erro(con, 1, "register", "registro", "b")
    linhas = {r["severity"]: r["eixo"] for r in con.execute(
        "SELECT severity, eixo FROM v_forma_funcao WHERE session_id=1")}
    assert linhas == {"marca_estrangeiro": "forma", "registro": "forma"}


def test_severity_nulo_vira_desconhecida(con):
    _sessao(con)
    _erro(con, 1, "genus", None)
    r = con.execute("SELECT eixo FROM v_forma_funcao WHERE session_id=1").fetchone()
    assert r["eixo"] == "desconhecida"


def test_a_legenda_carrega_a_ressalva_de_uma_engine_so(con):
    leg = con.execute(
        "SELECT legenda FROM metric_axes WHERE axis='forma_funcao'"
    ).fetchone()[0]
    assert "UMA chamada de modelo" in leg
    assert "I-2" in leg


def test_e_eixo_paralelo_nada_sai_da_fila(con):
    """C-9: a view não referencia `anki_write_queue` nem filtra nada."""
    sql = con.execute(
        "SELECT sql FROM sqlite_master WHERE name='v_forma_funcao'"
    ).fetchone()[0]
    assert "anki_write_queue" not in sql

"""F3.2 — contra-regressões. O que estes testes fixam é a UNIDADE da medida.

A tentação aqui é contar palavras por linha de `session_turns`. Isso compara os
92 fragmentos da sessão 5 contra os 13 parágrafos da sessão 6 e não significa
nada; os dois primeiros testes existem para que ninguém o faça de novo.
"""

from __future__ import annotations

import sqlite3

import pytest
from typer.testing import CliRunner

from tutor.cli.main import app
from tutor.session import harness as hn
from tutor.state import db


@pytest.fixture()
def con(tmp_path, monkeypatch):
    caminho = tmp_path / "t.db"
    monkeypatch.setenv("DB_PATH", str(caminho))
    from tutor.config import get_settings

    get_settings.cache_clear()
    c = db.connect(caminho)
    db.migrate(c, get_settings().migrations_dir)
    c.execute("INSERT INTO sessions (id, started_at, status, agenda) "
              "VALUES (1, '2026-08-06T10:00:00', 'completed', '{}')")
    yield c
    get_settings.cache_clear()


def _turnos(c: sqlite3.Connection, pares: list[tuple[str, str]]) -> None:
    for i, (quem, texto) in enumerate(pares):
        c.execute(
            "INSERT INTO session_turns (session_id, idx, speaker, text_live, "
            "created_at) VALUES (1, ?, ?, ?, '2026-08-06T10:00:00')",
            (i, quem, texto),
        )
    c.commit()


def test_fragmentos_contiguos_viram_UMA_fala(con):
    """O formato da sessão 5: um fragmento por linha."""
    _turnos(con, [("tutor", "Hast du eigentlich"), ("tutor", " schon mal"),
                  ("tutor", " was an deinem Fahrrad repariert"),
                  ("user", "Nein"),
                  ("tutor", "Nie?")])
    falas = hn.falas_da_tutora(con, 1)
    assert falas == ["Hast du eigentlich schon mal was an deinem Fahrrad repariert",
                     "Nie?"]


def test_a_cola_NAO_inventa_palavra_no_formato_fragmentado(con):
    """Colar com espaço criaria uma palavra a mais por fragmento.

    O espaço já vem DENTRO do fragmento (`' schon mal'`). Este teste é o que
    impede a verbosidade de subir 8x só por mudança de formato de gravação.
    """
    _turnos(con, [("tutor", "Hast du eigentlich"), ("tutor", " schon mal"),
                  ("tutor", " was an deinem Fahrrad repariert")])
    frag = hn.verbosidade(con, 1)

    con.execute("DELETE FROM session_turns")
    _turnos(con, [("tutor", "Hast du eigentlich schon mal was an deinem "
                            "Fahrrad repariert")])
    agreg = hn.verbosidade(con, 1)

    assert frag.total_palavras == agreg.total_palavras == 10
    assert frag.n == agreg.n == 1
    assert frag.linhas == 3 and agreg.linhas == 1
    assert agreg.agregado and not frag.agregado


def test_a_fala_final_sem_usuario_depois_CONTA(con):
    _turnos(con, [("user", "Hallo"), ("tutor", "Guten Tag mein Freund")])
    v = hn.verbosidade(con, 1)
    assert v.n == 1 and v.total_palavras == 4


def test_sessao_sem_fala_da_tutora_nao_inventa_mediana(con):
    _turnos(con, [("user", "Hallo")])
    v = hn.verbosidade(con, 1)
    assert v.n == 0 and v.mediana is None and v.maximo is None


def test_duas_falas_separadas_por_usuario_NAO_se_fundem(con):
    _turnos(con, [("tutor", "eins zwei drei"), ("user", "ja"),
                  ("tutor", "vier fünf")])
    v = hn.verbosidade(con, 1)
    assert v.n == 2 and v.minimo == 2 and v.maximo == 3


def test_as_tres_medidas_estao_nomeadas(con):
    """C-F3-5 exige as três; as de áudio moram em `loopback` e têm comando."""
    assert [n for n, _ in hn.MEDIDAS_DE_AUDIO] == ["inteligibilidade",
                                                   "perda_de_silaba"]
    assert not hasattr(hn, "MOTIVO_BLOQUEIO")


def test_o_comando_RENDERIZA_e_aponta_para_o_comando_de_audio(con):
    _turnos(con, [("tutor", "eins zwei drei"), ("user", "ja"),
                  ("tutor", "vier fünf")])
    r = CliRunner().invoke(app, ["harness", "run", "--session", "1"])
    assert r.exit_code == 0, r.output
    assert "verbosidade" in r.output
    assert "harness audio" in r.output

"""O molde da suíte é o mesmo schema — verificado em toda rodada, não uma vez.

`tests/conftest.py` troca 36 migrations por uma restauração de molde e ganha
32× no teste que pede banco. O risco desse tipo de troca não é dar erro: é
**deixar de dar**. Um molde que envelhece separado das migrations produz uma
suíte verde e rápida sobre um schema que não existe em lugar nenhum — a versão
de laboratório do 11º item do placar, view verde devolvendo zero linha.

Por isso a comparação mora aqui e não no comentário do conftest: ela roda junto
com tudo, e quebra na rodada em que alguém acrescentar uma migration que o
molde não reproduza.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def _schema(con) -> str:
    return "\n".join(
        f"{r[0]}|{r[1]}|{r[2]}|{r[3]}" for r in con.execute(
            "SELECT type, name, tbl_name, coalesce(sql,'') FROM sqlite_master "
            "ORDER BY type, name"))


@pytest.mark.migrate_real
def test_o_molde_tem_o_MESMO_schema_que_migrar_de_verdade(tmp_path, suite_rapida):
    """O teste que justifica a suíte inteira ser rápida.

    Marcado `migrate_real`: é o único da suíte que roda as 36 migrations uma a
    uma. Custa ~11 s, uma vez por rodada, e é o preço de saber que os outros
    600 não estão medindo outra coisa.
    """
    real = db.connect(tmp_path / "real.db")
    db.migrate(real, MIGR)

    molde = db.connect(tmp_path / "molde.db")
    suite_rapida._molde(MIGR).backup(molde)

    a, b = _schema(real), _schema(molde)
    assert a == b, "o molde divergiu das migrations"
    assert len(a) > 60_000, "dump pequeno demais: a comparação ficou vazia"
    assert real.execute(
        "SELECT count(*) FROM schema_migrations").fetchone()[0] == \
        molde.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]


@pytest.mark.migrate_real
def test_dado_semeado_por_migration_sobrevive_ao_molde(tmp_path, suite_rapida):
    """Schema igual não implica conteúdo igual: `INSERT` dentro de migration é
    fácil de perder num atalho que só copiasse DDL."""
    real = db.connect(tmp_path / "real.db")
    db.migrate(real, MIGR)
    molde = db.connect(tmp_path / "molde.db")
    suite_rapida._molde(MIGR).backup(molde)

    n = real.execute("SELECT count(*) FROM grammar_topics").fetchone()[0]
    assert n == 17, "as 17 categorias do §7 são semeadas por migration"
    assert molde.execute(
        "SELECT count(*) FROM grammar_topics").fetchone()[0] == n


def test_o_caminho_rapido_esta_MESMO_ligado(suite_rapida):
    """Se alguém desligar o conftest sem querer, a suíte volta a 43 min e
    ninguém repara — 43 min já foi o normal. Este teste repara."""
    assert db.migrate is suite_rapida._migrate_por_molde


def test_cada_teste_recebe_o_PROPRIO_arquivo(tmp_path):
    """O atalho que NÃO foi tomado: molde compartilhado seria estado vazando.

    Dois bancos, escrita num, o outro tem de continuar vazio.
    """
    a = db.connect(tmp_path / "a.db")
    db.migrate(a, MIGR)
    b = db.connect(tmp_path / "b.db")
    db.migrate(b, MIGR)

    a.execute("INSERT INTO sessions (id, started_at, agenda, status) "
              "VALUES (1, '2026-08-09T00:00:00', '{}', 'planned')")
    a.commit()

    assert a.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
    assert b.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


def test_o_molde_nao_carrega_lixo_de_teste_anterior(tmp_path, suite_rapida):
    """A outra ponta da mesma preocupação: o molde é escrito uma vez e só lido.

    Se um teste conseguisse sujá-lo, a sujeira apareceria no banco de todos os
    testes seguintes — e só em ordem aleatória alguém descobriria.
    """
    a = db.connect(tmp_path / "a.db")
    db.migrate(a, MIGR)
    a.execute("INSERT INTO sessions (id, started_at, agenda, status) "
              "VALUES (99, '2026-08-09T00:00:00', '{}', 'planned')")
    a.commit()
    assert suite_rapida._molde(MIGR).execute(
        "SELECT count(*) FROM sessions").fetchone()[0] == 0


def test_CHECK_e_FK_continuam_barrando_no_banco_restaurado(tmp_path):
    """Schema idêntico no dump é necessário e não suficiente: o que interessa é
    a restrição **agindo**. `PRAGMA foreign_keys` é por conexão, não por
    arquivo, e uma restauração desastrada poderia deixá-la de fora."""
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO session_turns (session_id, idx, speaker) "
                  "VALUES (99999, 1, 'bruno')")
        c.commit()


def test_migrate_repetido_devolve_lista_vazia(tmp_path):
    """Segunda chamada não é banco virgem: o molde não responde por ela, e
    fingir que sim daria "nada a aplicar" onde o certo é conferir."""
    c = db.connect(tmp_path / "t.db")
    primeira = db.migrate(c, MIGR)
    # Contado do diretório, não escrito à mão: a versão anterior deste teste
    # dizia `== 36` e quebrou na primeira migration acrescentada depois dele.
    assert len(primeira) == len(list(MIGR.glob("*.sql")))
    assert db.migrate(c, MIGR) == []


def test_migrate_PARCIAL_cai_na_via_real_e_aplica_o_que_falta(tmp_path):
    """O caso que o molde não sabe resolver, num diretório de migrations de
    brinquedo — o do projeto nunca fica pela metade."""
    d = tmp_path / "migr"
    d.mkdir()
    (d / "0001_a.sql").write_text("CREATE TABLE a (x INTEGER);", encoding="utf-8")
    c = db.connect(tmp_path / "t.db")
    assert db.migrate(c, d) == [1]

    (d / "0002_b.sql").write_text("CREATE TABLE b (y INTEGER);", encoding="utf-8")
    assert db.migrate(c, d) == [2]
    assert c.execute(
        "SELECT count(*) FROM sqlite_master WHERE name IN ('a','b')"
    ).fetchone()[0] == 2


def test_molde_novo_quando_o_CONTEUDO_das_migrations_muda(tmp_path, suite_rapida):
    """A chave do cache é o hash do conteúdo, não o caminho.

    Sem isso, acrescentar uma migration no meio de uma sessão de pytest daria
    molde velho para o teste novo, e o sintoma teria cara de bug de schema.
    """
    d = tmp_path / "migr"
    d.mkdir()
    (d / "0001_a.sql").write_text("CREATE TABLE a (x INTEGER);", encoding="utf-8")
    id1 = suite_rapida._identidade(d)
    (d / "0002_b.sql").write_text("CREATE TABLE b (y INTEGER);", encoding="utf-8")
    assert suite_rapida._identidade(d) != id1

    c = db.connect(tmp_path / "t.db")
    db.migrate(c, d)
    assert c.execute(
        "SELECT count(*) FROM sqlite_master WHERE name='b'").fetchone()[0] == 1

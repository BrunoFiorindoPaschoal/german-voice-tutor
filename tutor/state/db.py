"""Conexão e migrations versionadas do estado local."""

from __future__ import annotations

import datetime as dt
import pathlib
import sqlite3


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def n_palavras(texto: str | None) -> int:
    """Contagem de palavras usada pela quota de fala (bloco 6).

    Existe como função registrada no SQLite, e não como expressão SQL, para que
    a view e o Python contem palavras com **a mesma** implementação. Escrever
    `length(x) - length(replace(x, ' ', '')) + 1` na view criaria uma segunda
    definição de "palavra", que divergiria da primeira em espaço duplo, quebra
    de linha e tabulação — e divergiria em silêncio, que é o modo de falha que
    este projeto já viu nove vezes.

    O precedente é a collation `unicase`, que o schema v18 do Anki também exige
    registrar em runtime. O custo é o mesmo: `SELECT * FROM v_quota_fala` no
    shell do sqlite3 falha com "no such function". É o preço de ter uma
    definição só.
    """
    return len(texto.split()) if texto else 0


def _registrar_funcoes(con: sqlite3.Connection) -> None:
    con.create_function("n_palavras", 1, n_palavras, deterministic=True)


def connect(db_path: pathlib.Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    _registrar_funcoes(con)
    return con


def applied_versions(con: sqlite3.Connection) -> set[int]:
    con.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    return {r[0] for r in con.execute("SELECT version FROM schema_migrations")}


def migrate(con: sqlite3.Connection, migrations_dir: pathlib.Path) -> list[int]:
    """Aplica as migrations pendentes, cada uma em sua própria transação."""
    done = applied_versions(con)
    applied: list[int] = []

    for path in sorted(migrations_dir.glob("*.sql")):
        version = int(path.name.split("_", 1)[0])
        if version in done:
            continue
        sql = path.read_text(encoding="utf-8")
        with con:
            con.executescript(sql)
            con.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, now()),
            )
        applied.append(version)
    return applied

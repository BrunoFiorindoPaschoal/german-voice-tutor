"""Fresh start (2026-10-16): banco novo, só o perfil sobrevive.

Gera `data/tutor.db` do zero pelas migrations, copia as linhas de `profile`
do banco atual e apaga `data/sessions/*`, `data/sandbox` e `data/swarm`.
O banco antigo continua no git (tag `arquivo/anki-producao`).

    python scripts/fresh_start.py              # dry-run: só mostra
    python scripts/fresh_start.py --escrever   # faz
"""

from __future__ import annotations

import pathlib
import shutil
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tutor.state import db  # noqa: E402

DB = ROOT / "data" / "tutor.db"
APAGAR = [ROOT / "data" / "sessions", ROOT / "data" / "sandbox", ROOT / "data" / "swarm"]


def main() -> int:
    escrever = "--escrever" in sys.argv
    velho = sqlite3.connect(DB)
    velho.row_factory = sqlite3.Row
    perfil = [tuple(r) for r in velho.execute("SELECT * FROM profile")]
    cols = [d[1] for d in velho.execute("PRAGMA table_info(profile)")]
    n_sess = velho.execute("SELECT count(*) FROM sessions").fetchone()[0]
    print(f"banco atual: {n_sess} sessões; perfil: {len(perfil)} chaves (ficam)")
    for p in APAGAR:
        n = sum(1 for _ in p.rglob("*")) if p.exists() else 0
        print(f"apagar {p.relative_to(ROOT)} ({n} arquivos)")
    if not escrever:
        print("\ndry-run. Rode com --escrever para valer.")
        return 0

    velho.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    velho.close()
    novo_path = DB.with_name("tutor.db.novo")
    novo_path.unlink(missing_ok=True)
    novo = db.connect(novo_path)
    db.migrate(novo, ROOT / "migrations")
    marcas = ",".join("?" * len(cols))
    with novo:
        novo.executemany(
            f"INSERT OR REPLACE INTO profile ({','.join(cols)}) VALUES ({marcas})", perfil)
    novo.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    novo.close()

    for sufixo in ("", "-wal", "-shm"):
        pathlib.Path(str(DB) + sufixo).unlink(missing_ok=True)
    novo_path.rename(DB)
    for sufixo in ("-wal", "-shm"):
        pathlib.Path(str(novo_path) + sufixo).unlink(missing_ok=True)
    for p in APAGAR:
        shutil.rmtree(p, ignore_errors=True)
    (ROOT / "data" / "sessions").mkdir(parents=True, exist_ok=True)

    c = sqlite3.connect(DB)
    print(f"feito: {c.execute('SELECT count(*) FROM sessions').fetchone()[0]} sessões, "
          f"{c.execute('SELECT count(*) FROM profile').fetchone()[0]} chaves de perfil.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

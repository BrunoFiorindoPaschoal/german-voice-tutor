"""F5.29 — fecha os vereditos que `gramatica.julgar()` nunca fechou.

`julgar()` foi entregue na Fase 4 com teste verde e **zero chamadores**. Desde
o F5.29 o `eval run` a chama no fim, mas as sessões 10 e 11 já estavam
avaliadas quando o fio foi ligado, e reavaliar custa cota e move oito
dependentes (`tutor/evaluator/congelados.py`). Este script faz o que aquela
chamada teria feito, na ORDEM histórica — a sessão 10 julga o bloco da 9, a 11
julga o da 10 —, sem gastar nada.

O que ele NÃO consegue restaurar é `verdict_at`: o carimbo é o de hoje, não o do
dia em que a sessão julgadora rodou. Está declarado aqui porque um carimbo
errado numa coluna de data é a mesma família de «legenda errada» — e a coluna
que importa para o eixo, `verdict_session`, essa fica certa.

Zero API. `--escrever` para valer; sem ele mostra o que faria.

    .venv\\Scripts\\python scripts\\backfill_vereditos.py
    .venv\\Scripts\\python scripts\\backfill_vereditos.py --escrever
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                       # noqa: E402
from tutor.planner import gramatica                         # noqa: E402
from tutor.state import db                                  # noqa: E402


def main() -> int:
    escrever = "--escrever" in sys.argv
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)

    pendentes = list(con.execute(
        "SELECT b.session_id, b.category FROM grammar_blocks b "
        "WHERE b.verdict IS NULL ORDER BY b.session_id"))
    avaliadas = [r[0] for r in con.execute(
        "SELECT id FROM sessions WHERE status='evaluated' ORDER BY started_at")]
    print(f"blocos pendentes: {len(pendentes)} "
          f"({', '.join(f's{r[0]}/{r[1]}' for r in pendentes) or '—'})")
    print(f"sessões avaliadas, em ordem: {avaliadas}\n")

    if not escrever:
        print("--dry-run (default). Nada foi escrito. Rode com --escrever.")
        return 0

    total = 0
    for sid in avaliadas:
        fechados = gramatica.julgar(con, sid, db.now())
        for f in fechados:
            total += 1
            print(f"  sessão {sid} julga o bloco de {f['bloco_de']} "
                  f"({f['categoria']}): {f['verdict']} · "
                  f"{f['n_erros_depois']} erro(s) da categoria depois")
    print(f"\n{total} veredito(s) fechado(s). `verdict_at` é de hoje — ver o "
          f"cabeçalho deste arquivo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""F2.16.c — preenche `eval_run_id` das linhas anteriores à migration 0012.

Só faz o que é honesto: para as linhas `produced` já existentes, `occurred_at` É
o instante da rodada que as escreveu — o `production.registrar` gravava `now()`
no laço, e todas as linhas de uma rodada caem no mesmo segundo. Copiar esse
valor para `eval_run_id` não inventa nada; explicita o que já estava lá.

O que ele NÃO faz: não tenta adivinhar a rodada de linhas `targeted`, escritas
pelo plano e não pelo avaliador. Elas ficam com `eval_run_id` NULL, que é o
valor correto — não houve rodada de avaliador nenhuma por trás delas.

    .venv\\Scripts\\python scripts\\backfill_eval_run_id.py           # relatório
    .venv\\Scripts\\python scripts\\backfill_eval_run_id.py --escrever
"""

from __future__ import annotations

import argparse
import sqlite3


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--escrever", action="store_true",
                    help="sem esta flag, só mostra o que faria (C-4)")
    args = ap.parse_args()

    con = sqlite3.connect("data/tutor.db")
    con.row_factory = sqlite3.Row

    alvo = list(con.execute(
        "SELECT id, session_id, note_id, occurred_at FROM production_events "
        "WHERE event_type='produced' AND eval_run_id IS NULL ORDER BY id"))
    if not alvo:
        print("nada a fazer: toda linha `produced` já tem `eval_run_id`.")
        return

    rodadas: dict[str, int] = {}
    for r in alvo:
        rodadas[r["occurred_at"]] = rodadas.get(r["occurred_at"], 0) + 1
    print(f"{len(alvo)} linha(s) `produced` sem `eval_run_id`, em "
          f"{len(rodadas)} rodada(s):")
    for quando, n in sorted(rodadas.items()):
        print(f"  {quando}  →  {n} linha(s)")

    if not args.escrever:
        print("\n--dry-run (default). Repita com --escrever para gravar.")
        return

    with con:
        con.execute(
            "UPDATE production_events SET eval_run_id = occurred_at "
            "WHERE event_type='produced' AND eval_run_id IS NULL")
    print(f"\ngravado: {len(alvo)} linha(s).")


if __name__ == "__main__":
    main()

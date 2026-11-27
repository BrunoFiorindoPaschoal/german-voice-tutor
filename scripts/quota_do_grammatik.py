"""Fase 7, bloco 3.2 — a quota de fala do bloco `grammatik`, sessão a sessão.

Lê `tutor.session.quota.por_bloco` (a MESMA conta que a UI usa, C-F4-1) para
toda sessão com `fronteira='marca'` no bloco de gramática — não recalcula
nada, só lista. É o denominador que `PROPOSTA-MISSAO-TBLT.md` cita para
prever a quota do bloco de missão: se a missão troca "a tutora enuncia e
corrige" por "o aluno negocia dentro de um cenário", a quota do bloco de
missão tem de bater mais perto do piso de 60% do que isto bate.

Zero API. Não escreve nada.

    .venv\\Scripts\\python scripts\\quota_do_grammatik.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                # noqa: E402
from tutor.session import quota as Q                 # noqa: E402
from tutor.state import db                            # noqa: E402


def main() -> int:
    con = db.connect(get_settings().db_path)

    sessoes = [r["session_id"] for r in con.execute(
        "SELECT DISTINCT session_id FROM session_blocks "
        "WHERE kind='grammatik' AND fronteira='marca' ORDER BY session_id")]

    if not sessoes:
        print("nenhum bloco grammatik com fronteira='marca': nada a medir.")
        return 0

    print("QUOTA DE FALA DO BLOCO grammatik, por sessão\n")
    print(f"{'sessão':>7} {'palavras_bruno':>15} {'palavras_tutora':>16} "
          f"{'pct':>7}  veredito")

    pcts: list[float] = []
    for sid in sessoes:
        blocos = {b.kind: b for b in Q.por_bloco(con, sid)}
        g = blocos.get("grammatik")
        if g is None:
            continue
        if g.pct is not None:
            pcts.append(g.pct)
        pct_str = f"{g.pct:.1f}" if g.pct is not None else "—"
        print(f"{sid:>7} {g.palavras_bruno:>15} {g.palavras_tutora:>16} "
              f"{pct_str:>7}  {g.veredito}")

    if pcts:
        pcts_ord = sorted(pcts)
        n = len(pcts_ord)
        mediana = pcts_ord[n // 2] if n % 2 else \
            (pcts_ord[n // 2 - 1] + pcts_ord[n // 2]) / 2
        print(f"\nn={n} · mín {pcts_ord[0]:.1f} % · mediana {mediana:.1f} % · "
              f"máx {pcts_ord[-1]:.1f} %")
        print("Lembrete: `grammatik` não tem piso calibrado (Fase 6, decisão "
              "2) — os números acima não são reprovação, são o piso que a "
              "missão precisa bater para valer a pena trocar o formato.")

    return 0


if __name__ == "__main__":
    sys.exit(main())

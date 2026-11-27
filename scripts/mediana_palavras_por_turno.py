"""Fase 7, bloco 3.3 — mediana de palavras por turno do Bruno, por kind de
bloco.

`tutor/session/quota.py::N_MINIMO_PALAVRAS` já cita "o turno mediano da
tutora tem 40 palavras (p90 61) e o do Bruno tem 7 (p90 14)" — medido nas
sessões 6–9, formato livre. Este script refaz a mesma pergunta por `kind` de
`session_blocks` (aquecimento / grammatik / gespraech), que é o denominador
que falta para a previsão pré-registrada de `PROPOSTA-MISSAO-TBLT.md`: se a
missão promete "o aluno fala mais por turno", o número tem de nascer aqui,
ANTES de qualquer sessão de missão rodar.

Zero API. Não escreve nada.

    .venv\\Scripts\\python scripts\\mediana_palavras_por_turno.py
"""

from __future__ import annotations

import collections
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                # noqa: E402
from tutor.session.latency import _quantil            # noqa: E402
from tutor.state import db                             # noqa: E402


def _n_palavras(texto: str | None) -> int:
    return len((texto or "").split())


def main() -> int:
    con = db.connect(get_settings().db_path)

    # bloco: kind + janela, por sessão. Sessão sem session_blocks é 'livre'.
    por_kind: dict[str, list[int]] = collections.defaultdict(list)

    for s in con.execute("SELECT id FROM sessions ORDER BY id"):
        sid = s["id"]
        blocos = list(con.execute(
            "SELECT kind, t_start_ms, t_end_ms, fronteira FROM session_blocks "
            "WHERE session_id=? ORDER BY t_start_ms", (sid,)))
        turnos = list(con.execute(
            "SELECT text_live, started_ms FROM session_turns "
            "WHERE session_id=? AND speaker='user'", (sid,)))
        if not blocos:
            for t in turnos:
                n = _n_palavras(t["text_live"])
                if n:
                    por_kind["livre"].append(n)
            continue
        for b in blocos:
            if b["fronteira"] != "marca":
                continue          # janela não medida — não entra na mediana
            for t in turnos:
                if t["started_ms"] is None:
                    continue
                if t["started_ms"] < b["t_start_ms"]:
                    continue
                if b["t_end_ms"] is not None and t["started_ms"] > b["t_end_ms"]:
                    continue
                n = _n_palavras(t["text_live"])
                if n:
                    por_kind[b["kind"]].append(n)

    if not por_kind:
        print("nenhum turno do Bruno com started_ms: nada a medir.")
        return 0

    print("MEDIANA DE PALAVRAS POR TURNO DO BRUNO, por kind de bloco\n")
    print(f"{'kind':<12} {'n_turnos':>9} {'mín':>5} {'mediana':>8} "
          f"{'p90':>6} {'máx':>5}")
    for kind, valores in sorted(por_kind.items()):
        med = _quantil(valores, 0.5)
        p90 = _quantil(valores, 0.9)
        print(f"{kind:<12} {len(valores):>9} {min(valores):>5} "
              f"{med:>8.1f} {p90:>6.1f} {max(valores):>5}")

    print("\nSó janelas com `fronteira='marca'` entram (a mesma regra da "
          "quota de bloco) — janela declarada mistura conversa livre com o "
          "drill, e o achado do F5.1 foi exatamente esse.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

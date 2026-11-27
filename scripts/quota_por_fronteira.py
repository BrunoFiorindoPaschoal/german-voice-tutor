"""Fase 7, bloco 1.1 — quanto o turno-marca pesa na quota de bloco, medido.

`tutor/session/fronteira.py::aplicar()` fecha o bloco que a marca encerra em
`t_end_ms = marca.t_ms` (= `ended_ms` do próprio turno que anuncia a
transição) e abre o bloco seguinte em `t_start_ms = marca.t_ms + 1`. O turno
da marca tem, por construção, `started_ms <= t_end_ms` e nunca
`started_ms >= t_end_ms + 1` — ele cai inteiro no bloco que FECHA, nunca no
que abre.

Isso não é necessariamente errado — é natural que o anúncio "Soweit der
Grammatikblock." conte como fala da tutora dentro do bloco de gramática, já
que é ela quem fala. O que este script mede é o TAMANHO do efeito: quantas
palavras o turno-marca sozinho contribui para `palavras_tutora` do bloco que
fecha, e o quanto isso move `pct` (a quota do Bruno) para baixo. Zero API,
zero escrita — só leitura de `v_quota_fala` e `session_turns` contra o banco
real.

Uso:

    .venv\\Scripts\\python scripts\\quota_por_fronteira.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                 # noqa: E402
from tutor.session import fronteira as F               # noqa: E402
from tutor.state import db                             # noqa: E402


def n_palavras(texto: str | None) -> int:
    if not texto:
        return 0
    return len(texto.split())


def main() -> int:
    con = db.connect(get_settings().db_path)

    sessoes = [r["session_id"] for r in con.execute(
        "SELECT DISTINCT session_id FROM session_blocks WHERE fronteira='marca' "
        "ORDER BY session_id")]

    if not sessoes:
        print("nenhuma sessão com fronteira='marca': nada a medir.")
        return 0

    print("QUOTA POR BLOCO, COM E SEM O TURNO-MARCA\n")
    print(f"{'sessão':>7} {'bloco':<11} {'pct atual':>10} {'palavras_marca':>15} "
          f"{'pct sem marca':>14} {'delta':>8}")

    total_delta = []
    for sid in sessoes:
        blocos = {r["kind"]: dict(r) for r in con.execute(
            "SELECT kind, t_start_ms, t_end_ms, fronteira FROM session_blocks "
            "WHERE session_id=?", (sid,))}
        for alvo, fecha, _abre in F._FRONTEIRAS:
            marca = F.detectar(con, sid, alvo)
            if marca is None or fecha not in blocos:
                continue
            b = blocos[fecha]
            if b["fronteira"] != "marca":
                continue

            rows = list(con.execute(
                "SELECT speaker, text_live, started_ms FROM session_turns "
                "WHERE session_id=? AND started_ms IS NOT NULL "
                "AND started_ms >= ? AND (? IS NULL OR started_ms <= ?)",
                (sid, b["t_start_ms"], b["t_end_ms"], b["t_end_ms"])))

            palavras_bruno = sum(n_palavras(r["text_live"]) for r in rows
                                  if r["speaker"] == "user")
            palavras_tutora = sum(n_palavras(r["text_live"]) for r in rows
                                   if r["speaker"] == "tutor")
            total = palavras_bruno + palavras_tutora
            pct_atual = (100.0 * palavras_bruno / total) if total else None

            # O turno-marca em si, pelo idx que `detectar()` achou.
            marca_texto = con.execute(
                "SELECT text_live FROM session_turns WHERE session_id=? AND idx=?",
                (sid, marca.turn_idx)).fetchone()
            palavras_marca = n_palavras(marca_texto["text_live"]) if marca_texto else 0

            palavras_tutora_sem = palavras_tutora - palavras_marca
            total_sem = palavras_bruno + palavras_tutora_sem
            pct_sem = (100.0 * palavras_bruno / total_sem) if total_sem else None

            delta = (pct_sem - pct_atual) if (pct_atual is not None and pct_sem is not None) else None
            if delta is not None:
                total_delta.append(delta)

            def fmt(v):
                return f"{v:.1f}" if v is not None else "—"

            print(f"{sid:>7} {fecha:<11} {fmt(pct_atual):>10} {palavras_marca:>15} "
                  f"{fmt(pct_sem):>14} {fmt(delta):>8}")

    if total_delta:
        total_delta.sort()
        print(f"\nn={len(total_delta)} blocos afetados. "
              f"delta mín {total_delta[0]:.2f} pp · mediana "
              f"{total_delta[len(total_delta)//2]:.2f} pp · máx {total_delta[-1]:.2f} pp")
    else:
        print("\nnenhum bloco com marca detectada e denominador não-zero.")

    return 0


if __name__ == "__main__":
    sys.exit(main())

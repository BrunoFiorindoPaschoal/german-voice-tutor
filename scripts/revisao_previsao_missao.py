"""Fase 7, bloco 3.1 — os quatro números que faltavam para o pré-registro não
nascer com zona morta, viés de razão, ou mistura de formato.

Resposta do Bruno ao STOP POINT A (2026-08-16): quatro emendas antes de
qualquer código do Bloco 4 em diante. Este script produz os números que elas
exigem — nenhum deles estava calculado em nenhum script anterior:

1. quarta métrica ABSOLUTA (palavras do Bruno por minuto de bloco), imune ao
   viés de razão que a quota (%) tem;
2. confirma que `quota_do_grammatik.py` já lê a view PÓS-conserto do Bloco 1
   (a migration 0052 mudou `v_quota_fala`, e este script lê exatamente essa
   view — não há número duplo a comparar, só a declaração de qual é);
3. a mesma quota, quebrada por `formato_completo` (v3 × v4), com o n de cada.

Zero API. Não escreve nada.

    .venv\\Scripts\\python scripts\\revisao_previsao_missao.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                 # noqa: E402
from tutor.session import quota as Q                  # noqa: E402
from tutor.session.latency import _quantil            # noqa: E402
from tutor.state import db                            # noqa: E402


def main() -> int:
    con = db.connect(get_settings().db_path)

    sessoes = [r["session_id"] for r in con.execute(
        "SELECT DISTINCT session_id FROM session_blocks "
        "WHERE kind='grammatik' AND fronteira='marca' ORDER BY session_id")]
    if not sessoes:
        print("nenhum bloco grammatik com fronteira='marca': nada a medir.")
        return 0

    # ---------------------------------------------------- 1. palavras/min
    print("1 — PALAVRAS DO BRUNO POR MINUTO DE BLOCO (grammatik)\n")
    print(f"{'sessão':>7} {'palavras':>9} {'ms_bloco':>9} {'min':>6} "
          f"{'pal/min':>8}  formato")
    por_min: list[float] = []
    for sid in sessoes:
        blocos = {b.kind: b for b in Q.por_bloco(con, sid)}
        g = blocos.get("grammatik")
        if g is None or g.t_end_ms is None:
            continue
        ms = g.t_end_ms - g.t_start_ms
        minutos = ms / 60000.0
        if minutos <= 0:
            continue
        pm = g.palavras_bruno / minutos
        por_min.append(pm)
        fc = con.execute(
            "SELECT formato_completo FROM v_experimento WHERE session_id=?",
            (sid,)).fetchone()
        print(f"{sid:>7} {g.palavras_bruno:>9} {ms:>9} {minutos:>6.1f} "
              f"{pm:>8.1f}  {fc['formato_completo'] if fc else '?'}")

    if por_min:
        med = _quantil(por_min, 0.5)
        print(f"\nn={len(por_min)} · mín {min(por_min):.1f} · mediana "
              f"{med:.1f} · máx {max(por_min):.1f} palavras/min")
    print("\nEsta métrica é ABSOLUTA: quota (%) sobe se a tutora falar menos,\n"
          "mesmo que o Bruno fale menos também. Palavras/min só sobe se ELE\n"
          "falar mais. As duas juntas são o que decide se a missão melhorou\n"
          "ou só mudou o denominador.")

    # ---------------------------------------- 2. declaração pré/pós conserto
    print("\n\n2 — PROCEDÊNCIA DO NÚMERO DE QUOTA\n")
    print("`Q.por_bloco()` lê `v_quota_fala` (migrations/0042 + 0052). A "
          "migration 0052 (Bloco 1.1 desta fase, commit 343ccad) é a que tira "
          "o turno-marca do lado do bloco que fecha. Os números deste script "
          "e de `quota_do_grammatik.py`, rodados HOJE contra o banco real, "
          "são portanto PÓS-conserto — não há um número 'antes' e um "
          "'depois' a reconciliar: o banco real só tem um schema, e é o "
          "corrigido. A mediana de 24,2 % citada em PROPOSTA-MISSAO-TBLT.md "
          "§1.2 já é pós-0052.")

    # ------------------------------------------------- 3. quota por formato
    print("\n\n3 — QUOTA DO BLOCO grammatik, QUEBRADA POR FORMATO\n")
    por_formato: dict[str, list[float]] = {}
    for sid in sessoes:
        blocos = {b.kind: b for b in Q.por_bloco(con, sid)}
        g = blocos.get("grammatik")
        if g is None or g.pct is None:
            continue
        fc = con.execute(
            "SELECT formato_completo FROM v_experimento WHERE session_id=?",
            (sid,)).fetchone()
        chave = fc["formato_completo"] if fc else "desconhecido"
        por_formato.setdefault(chave, []).append(g.pct)

    for chave, valores in sorted(por_formato.items()):
        valores_ord = sorted(valores)
        n = len(valores_ord)
        if n == 1:
            med = valores_ord[0]
        else:
            med = _quantil(valores_ord, 0.5)
        print(f"{chave:<20} n={n} · valores={[f'{v:.1f}' for v in valores_ord]} "
              f"· mediana {med:.1f} %")

    print("\nComparar a missão contra a mediana MISTA (24,2 %, as 7 juntas) "
          "seria a mesma soma de células que `experimento.py::agregar` "
          "recusa fazer entre versões de formato. A missão nasce em "
          "dois_blocos/v5 (Bloco 9) — o formato mais próximo dela é o v4 "
          "(16, 18), não o v3 (10, 11, 12, 13, 15): v4 é quem já tirou o "
          "teto de 25 min e mudou quem encerra a sessão.")

    return 0


if __name__ == "__main__":
    sys.exit(main())

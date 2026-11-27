"""Fase 7, bloco 3.1 — quanto da fala da tutora no drill é tarefa, correção
ou resto.

`PROPOSTAS-DE-RITMO-DO-BLOCO.md` §3 mediu isso à MÃO para a sessão 10: 437
palavras da tutora contra 104 dele, metade emissão de tarefa, 112 delas a
mesma frase-moldura 16 vezes. Este script reproduz a mesma pergunta,
mecanicamente, para toda sessão com bloco `grammatik` medido — e não assume
quais sessões vão responder; lê o banco.

### O que conta como quê

Para cada turno da TUTORA dentro da janela do bloco `grammatik`
(`fronteira='marca'` — sem isso a janela é o alvo de desenho, não o bloco de
fato, e o F5.1 já mediu o preço de contar sobre janela declarada):

- palavras dentro de um casamento de `_TAREFA` (`Aufgabe N: …`) → **tarefa**;
- palavras dentro de `_CERTA` (`Richtig: …`) ou `_KORREKT` (`Korrekt.`) →
  **correção**;
- o resto do turno (perguntas, explicações, frase-moldura de autoavaliação)
  → **resto**.

Os três regexes são IMPORTADOS de `tutor/session/pos.py`, não copiados — a
mesma regra do `itens_por_categoria.py` com `EXIGENCIA`: duas cópias
divergiriam no dia em que o formato de emissão mudasse.

Zero API. Não escreve nada.

    .venv\\Scripts\\python scripts\\composicao_do_drill.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                        # noqa: E402
from tutor.session.pos import _CERTA, _KORREKT, _TAREFA       # noqa: E402
from tutor.state import db                                   # noqa: E402


def _n_palavras(texto: str) -> int:
    return len(texto.split())


def compor(texto: str) -> tuple[int, int, int]:
    """`(palavras_tarefa, palavras_correcao, palavras_resto)` de UM turno."""
    marcado_tarefa = sum(_n_palavras(m.group(0)) for m in _TAREFA.finditer(texto))
    marcado_correcao = (
        sum(_n_palavras(m.group(0)) for m in _CERTA.finditer(texto))
        + sum(_n_palavras(m.group(0)) for m in _KORREKT.finditer(texto)))
    total = _n_palavras(texto)
    resto = max(0, total - marcado_tarefa - marcado_correcao)
    return marcado_tarefa, marcado_correcao, resto


def main() -> int:
    con = db.connect(get_settings().db_path)

    sessoes = [r["session_id"] for r in con.execute(
        "SELECT DISTINCT session_id FROM session_blocks "
        "WHERE kind='grammatik' AND fronteira='marca' ORDER BY session_id")]

    if not sessoes:
        print("nenhum bloco grammatik com fronteira='marca': nada a medir.")
        return 0

    print("COMPOSIÇÃO DO DRILL — palavras da tutora, por categoria\n")
    print(f"{'sessão':>7} {'tarefa':>8} {'correção':>9} {'resto':>7} "
          f"{'total':>7} {'%tarefa':>8} {'%correção':>10} {'%resto':>7}")

    agregados = {"tarefa": 0, "correcao": 0, "resto": 0}
    for sid in sessoes:
        b = con.execute(
            "SELECT t_start_ms, t_end_ms FROM session_blocks "
            "WHERE session_id=? AND kind='grammatik'", (sid,)).fetchone()
        turnos = con.execute(
            "SELECT text_live FROM session_turns "
            "WHERE session_id=? AND speaker='tutor' AND started_ms IS NOT NULL "
            "AND started_ms >= ? AND (? IS NULL OR started_ms <= ?)",
            (sid, b["t_start_ms"], b["t_end_ms"], b["t_end_ms"])).fetchall()

        pt = pc = pr = 0
        for t in turnos:
            a, c, r = compor(t["text_live"] or "")
            pt += a
            pc += c
            pr += r
        total = pt + pc + pr
        agregados["tarefa"] += pt
        agregados["correcao"] += pc
        agregados["resto"] += pr

        def pct(v):
            return f"{100.0 * v / total:.1f}" if total else "—"

        print(f"{sid:>7} {pt:>8} {pc:>9} {pr:>7} {total:>7} "
              f"{pct(pt):>8} {pct(pc):>10} {pct(pr):>7}")

    total_geral = sum(agregados.values())
    print(f"\nagregado ({len(sessoes)} sessão(ões)): {agregados['tarefa']} "
          f"tarefa · {agregados['correcao']} correção · {agregados['resto']} "
          f"resto · {total_geral} total")
    if total_geral:
        print(f"  %tarefa={100.0*agregados['tarefa']/total_geral:.1f}  "
              f"%correção={100.0*agregados['correcao']/total_geral:.1f}  "
              f"%resto={100.0*agregados['resto']/total_geral:.1f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

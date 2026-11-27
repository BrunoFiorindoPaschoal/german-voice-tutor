"""Fase 7, bloco 8 — o eixo forma × função, contra o banco real.

Reproduz os números de sobreposição de categoria entre os dois lados antes
de citá-los em qualquer doc: quanto de CADA categoria de erro (`genus`,
`konnektor`, etc.) cai do lado `forma` e quanto cai do lado `funcao`, pela
view `v_forma_funcao` (migration `0057`).

Zero API. Não escreve nada — eixo paralelo (C-9), nada sai da fila.

    .venv\\Scripts\\python scripts\\forma_funcao_categoria_cruzada.py
"""

from __future__ import annotations

import collections
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                 # noqa: E402
from tutor.state import db                            # noqa: E402


def main() -> int:
    con = db.connect(get_settings().db_path)

    linhas = list(con.execute(
        "SELECT category, eixo, sum(n) AS n FROM v_forma_funcao "
        "GROUP BY category, eixo ORDER BY category, eixo"))
    if not linhas:
        print("nenhum error_event com severity: nada a medir.")
        return 0

    por_cat: dict[str, dict[str, int]] = collections.defaultdict(dict)
    for r in linhas:
        por_cat[r["category"]][r["eixo"]] = r["n"]

    total_geral = collections.Counter()
    print("FORMA × FUNÇÃO, POR CATEGORIA DE ERRO\n")
    print(f"{'categoria':<26} {'forma':>7} {'funcao':>7} {'desconh.':>9} "
          f"{'total':>7}")
    for cat, eixos in sorted(por_cat.items()):
        forma = eixos.get("forma", 0)
        funcao = eixos.get("funcao", 0)
        desc = eixos.get("desconhecida", 0)
        tot = forma + funcao + desc
        total_geral["forma"] += forma
        total_geral["funcao"] += funcao
        total_geral["desconhecida"] += desc
        print(f"{cat:<26} {forma:>7} {funcao:>7} {desc:>9} {tot:>7}")

    tot = sum(total_geral.values())
    print(f"\nagregado: {total_geral['forma']} forma · "
          f"{total_geral['funcao']} função · "
          f"{total_geral['desconhecida']} desconhecida · {tot} total")
    if tot:
        print(f"  %forma={100.0*total_geral['forma']/tot:.1f}  "
              f"%função={100.0*total_geral['funcao']/tot:.1f}  "
              f"%desconhecida={100.0*total_geral['desconhecida']/tot:.1f}")

    print("\nRESSALVA: severity vem de UMA chamada de modelo, sem o gate de "
          "duas engines que `category` tem (I-2). Eixo PARALELO — nada sai "
          "da fila de cards por causa dele (C-9).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

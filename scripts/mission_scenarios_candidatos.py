"""Fase 7, bloco 6 — candidatos a `mission_scenarios`, contra as 18 agendas
reais.

Regra de admissão fixada em `PROPOSTA-MISSAO-TBLT.md` §3.1 (revisão do
Bloco 3.1): nenhum cenário exige mais de 3 palavras de uma classe, e precisa
ser cumprível em ≥15 das 18 agendas. Este script aplica a MESMA função
(`classes_por_sessao`, `EXIGENCIA`-like check) que `itens_por_categoria.py`
já usa para os tópicos de gramática — reaproveitada, não copiada com outra
forma.

Zero API. Não escreve nada — a migration do Bloco 6 só grava os
sobreviventes (≥15/18), à mão, depois de ler esta saída.

    .venv\\Scripts\\python scripts\\mission_scenarios_candidatos.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                       # noqa: E402
from tutor.state import db                                  # noqa: E402

sys.path.insert(0, str(RAIZ / "scripts"))
from itens_por_categoria import classes_por_sessao           # noqa: E402

#: (nome, papel-resumo, foco gramatical, exigência (classe|None, n<=3))
CANDIDATOS = [
    ("wohnungssuche", "negociar defeitos achados numa visita de apartamento",
     "adjektivdeklination", ("nomen", 3)),
    ("kundenbeschwerde", "devolver um produto com defeito, pedir reembolso",
     "konjunktiv", (None, 0)),
    ("terminverschiebung", "renegociar um conflito de agenda no trabalho",
     "verbstellung", (None, 0)),
    ("wegverhandlung", "combinar um ponto de encontro que não é óbvio",
     "wechselpraeposition", (None, 0)),
    ("reklamation_telefon", "reclamar por telefone, formal, depois informal "
     "com um colega sobre o mesmo caso", "register", (None, 0)),
    ("bewerbungsgespraech", "negociar responsabilidades numa entrevista",
     "kasus_rektion", ("verb", 3)),
]


def main() -> int:
    con = db.connect(get_settings().db_path)
    por_sessao = classes_por_sessao(con)
    if not por_sessao:
        print("nenhuma agenda gravada: nada a medir.")
        return 0

    n = len(por_sessao)
    print(f"CANDIDATOS A mission_scenarios — contra {n} agendas reais\n")
    print(f"{'cenário':<22} {'foco':<20} {'exige':<12} {'cumpre':>10}  admite?")
    sobreviventes = []
    for nome, papel, foco, (classe, qtd) in CANDIDATOS:
        if classe is None:
            ok = n  # sem exigência de classe — sempre cumprível
        else:
            ok = sum(1 for c in por_sessao.values() if c.get(classe, 0) >= qtd)
        admite = ok >= 15
        exige_txt = "—" if classe is None else f"{qtd} {classe}"
        print(f"{nome:<22} {foco:<20} {exige_txt:<12} {f'{ok}/{n}':>10}  "
              f"{'SIM' if admite else 'NÃO — abaixo de 15/18'}")
        if admite:
            sobreviventes.append((nome, papel, foco, classe, qtd))

    print(f"\n{len(sobreviventes)} de {len(CANDIDATOS)} candidatos admitidos "
          f"(regra: >=15/{n}).")
    if len(sobreviventes) > 6:
        print("Mais de 6 admitidos — o seed usa só os 6 primeiros na ordem "
              "acima (decisão do Bruno: 4 a 6 cenários, não mais).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

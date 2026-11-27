"""F5.28 — a regra 0a promete itens que a agenda pode não ter.

O prompt do bloco de gramática diz, literalmente, «Die Liste oben gibt dir N
davon» — a lista acima te dá N desses. `N` vem de
`prompt._ITENS_PRIMEIRA_RODADA`, e é o numeral que está escrito por extenso na
tarefa da categoria. Mas a lista acima é a **agenda do dia**, montada pelo
planner por `stability` e por lista de origem, e ela não sabe nada sobre classe
de palavra.

Na sessão 11 o tópico foi `genus`, a tarefa é «Nenne fünf Substantive» e a
agenda trouxe **quatro** substantivos em dez alvos. A tutora fez a única coisa
disponível: usou os alvos que havia, e seis dos dez itens do drill eram verbos e
um adjetivo. Ela pediu o artigo de `zusammenpassen`, `finden` e `ragen`,
nominalizando-os («das Zusammenpassen»), e o Bruno protestou duas vezes —
«zusammenpassen ist ein Verb», «Hagen ist eine Verb».

Isto NÃO é o modelo desobedecendo. É a regra 0a afirmando um fato sobre a lista
que ninguém verificou contra a lista.

Este script mede o tamanho do buraco, por categoria e por sessão. Zero API, e
não muda nada: `PROPOSTAS-DE-RITMO-DO-BLOCO.md` §6 tem as saídas, e nenhuma foi
implementada — mexer no prompt é mudança de FORMATO, e o formato está congelado
em `dois_blocos/v3` desde a sessão 10.

Uso:

    .venv\\Scripts\\python scripts\\itens_por_categoria.py
"""

from __future__ import annotations

import collections
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                       # noqa: E402
from tutor.planner import prompt as pr                      # noqa: E402
from tutor.planner.gramatica import EXIGENCIA               # noqa: E402
from tutor.state import db                                  # noqa: E402

# `EXIGENCIA` MUDOU DE CASA na Fase 6 (F6.4). Ela era daqui, e a S1 precisou
# dela dentro de `gramatica.escolher()` para poder recusar tópico incumprível.
# Manter uma cópia aqui divergiria no dia em que o texto do prompt mudasse — e
# a cópia que divergisse recusaria (ou aceitaria) um tópico em silêncio. Este
# script passa a MEDIR a mesma regra que o planner aplica.


def classes_por_sessao(con) -> dict[int, collections.Counter]:
    saida: dict[int, collections.Counter] = {}
    for r in con.execute("SELECT id, agenda FROM sessions WHERE agenda IS NOT NULL"
                         " ORDER BY id"):
        try:
            alvos = json.loads(r["agenda"])["targets"]
        except (ValueError, KeyError, TypeError):
            continue
        if not alvos:
            continue
        saida[r["id"]] = collections.Counter(a.get("wortart") for a in alvos)
    return saida


def main() -> int:
    con = db.connect(get_settings().db_path)
    por_sessao = classes_por_sessao(con)
    if not por_sessao:
        print("nenhuma agenda gravada: nada a medir.")
        return 0

    print("AGENDAS REAIS — classe de palavra por sessão\n")
    print(f"{'sessão':>7} {'alvos':>6} {'nomen':>6} {'verb':>6} {'outros':>7}")
    for sid, c in sorted(por_sessao.items()):
        tot = sum(c.values())
        print(f"{sid:>7} {tot:>6} {c.get('nomen', 0):>6} {c.get('verb', 0):>6} "
              f"{tot - c.get('nomen', 0) - c.get('verb', 0):>7}")

    nomes = sorted(c.get("nomen", 0) for c in por_sessao.values())
    verbos = sorted(c.get("verb", 0) for c in por_sessao.values())
    print(f"\nsubstantivos por agenda: mín {nomes[0]} · mediana "
          f"{nomes[len(nomes) // 2]} · máx {nomes[-1]}   (n={len(nomes)})")
    print(f"verbos por agenda:       mín {verbos[0]} · mediana "
          f"{verbos[len(verbos) // 2]} · máx {verbos[-1]}")

    print("\n\nO QUE A REGRA 0a PROMETE, CONTRA O QUE A AGENDA ENTREGA\n")
    print(f"{'categoria':<26} {'pede':<14} {'agendas que cumprem':>20}")
    faltantes = []
    for cat in pr._ITENS_PRIMEIRA_RODADA:
        classe, n = EXIGENCIA[cat]
        if classe is None:
            print(f"{cat:<26} {'—':<14} {'não usa a agenda':>20}")
            continue
        ok = sum(1 for c in por_sessao.values() if c.get(classe, 0) >= n)
        marca = "" if ok == len(por_sessao) else "   <-- NEM SEMPRE"
        print(f"{cat:<26} {f'{n} {classe}':<14} "
              f"{f'{ok} de {len(por_sessao)}':>20}{marca}")
        if ok < len(por_sessao):
            faltantes.append((cat, classe, n, ok))

    print("\n\nE O ORÇAMENTO INTEIRO (10 tarefas), não só a primeira rodada\n")
    print("A regra 0a manda continuar «mit NEUEN Items derselben Art» até 10.")
    print("Se a categoria tira item da agenda, 10 tarefas querem 10 itens da")
    print("classe certa — e nenhuma agenda da história chegou perto:\n")
    for classe in ("nomen", "verb"):
        melhor = max(c.get(classe, 0) for c in por_sessao.values())
        print(f"  {classe:<6} máximo já visto numa agenda: {melhor} · "
              f"orçamento pede 10 -> faltam {10 - melhor}")
    print("\n  A tutora fecha essa diferença inventando itens, que é o que a")
    print("  regra 0b manda. O problema não é ela inventar: é a regra 0a")
    print("  afirmar um número sobre uma lista que ninguém conferiu, e a")
    print("  invenção sair da classe pedida sem que nada acuse.")

    # --------------------------------------------------------------- S1
    # F6.4. O efeito da recusa, contra as agendas reais: quantas vezes cada
    # tópico SERIA escolhido antes e depois. Simulado com o estado de gramática
    # de hoje, variando só a agenda — é a comparação que a decisão 3 pede.
    from tutor.planner import gramatica as G

    print("\n\nEFEITO DA S1 — o tópico que a escolha daria, agenda a agenda\n")
    print(f"{'sessão':>7} {'sem S1':<24} {'com S1':<24} {'mudou?':>7}")
    antes_c: collections.Counter = collections.Counter()
    depois_c: collections.Counter = collections.Counter()
    hoje = db.now()
    for sid, classes in sorted(por_sessao.items()):
        antes, _ = G.escolher(con, hoje, metade="rotativo")
        depois, _ = G.escolher(con, hoje, metade="rotativo",
                               classes_da_agenda=dict(classes))
        a = antes[0][0] if antes else "—"
        d = depois[0][0] if depois else "—"
        antes_c[a] += 1
        depois_c[d] += 1
        print(f"{sid:>7} {a:<24} {d:<24} {'SIM' if a != d else '':>7}")

    print(f"\n{'tópico':<26} {'sem S1':>8} {'com S1':>8}")
    for cat in sorted(set(antes_c) | set(depois_c)):
        print(f"{cat:<26} {antes_c[cat]:>8} {depois_c[cat]:>8}")

    print("\nCUSTO DECLARADO: os tópicos caros deixam de ser escolhidos. "
          "`genitiv`\npede OITO substantivos e nenhuma agenda da história os "
          "teve — com a S1 ele\nnão acontece. Isso é decisão PEDAGÓGICA "
          "disfarçada de filtro técnico, e a\nsaída de verdade é a S3 (a "
          "classe de cada alvo vai ao prompt), que é\nmudança de formato.")

    if faltantes:
        print(f"\n{len(faltantes)} categoria(s) com promessa não garantida. "
              f"O PROMPT continua intocado: mexer nele é mudança de FORMATO "
              f"(C-F5-1) e o formato está em dois_blocos/v3 com n=2. O que "
              f"mudou na Fase 6 foi a ESCOLHA — a S1 recusa o tópico "
              f"incumprível e cai para o seguinte, sem tocar no texto do "
              f"prompt. As outras saídas seguem em "
              f"PROPOSTAS-DE-RITMO-DO-BLOCO.md §6.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

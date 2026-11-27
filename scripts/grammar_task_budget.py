"""Fase 5, bloco 5 — quantas tarefas cada configuração produz.

Offline, zero API, zero rede. Duas tabelas:

1. **os candidatos de orçamento**, com a duração estimada de cada um na faixa
   medida por tarefa (12,0 s a 63,0 s, ambos da sessão 9);
2. **as 17 categorias**, com quantas tarefas a primeira rodada de cada uma
   produz e quantas rodadas ela precisa para fechar o orçamento escolhido.

A segunda é a que mostra por que o bloco da sessão 9 acabou: **nenhuma
categoria fecha o orçamento em uma rodada**, e antes desta fase a primeira
rodada era o bloco inteiro.

    .venv\\Scripts\\python scripts\\grammar_task_budget.py
"""

from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from tutor.planner import orcamento  # noqa: E402
from tutor.planner.prompt import _ITENS_PRIMEIRA_RODADA  # noqa: E402


def main() -> int:
    lo, hi = orcamento.FAIXA_SEG_POR_TAREFA
    print("Faixa medida por tarefa (sessão 9, n = 1 sessão):")
    print(f"  {lo:.1f} s  drill de palavra única, 5 tarefas em 60,1 s")
    print(f"  {hi:.1f} s  mediana do ciclo tutora → tutora na conversa livre, "
          f"7 ciclos")
    print(f"  teto do bloco: {orcamento.TETO_MS // 1000} s\n")

    print("candidatos de orçamento")
    print(f"{'tarefas':>8}  {'mín':>7}  {'máx':>7}  {'cabe no teto':>13}")
    for c in orcamento.configuracoes():
        marca = " ←" if c["escolhido"] else ""
        print(f"{c['n_tarefas']:>8}  {c['estimativa_min_s']:>6} s  "
              f"{c['estimativa_max_s']:>6} s  {c['cabe_no_teto']:>13}{marca}")
    print("\n  `sempre` = curto demais para a janela declarada.")
    print("  `nunca`  = o teto chega antes de o orçamento fechar.")
    print("  `talvez` = a estimativa cruza o teto. É o único veredito honesto")
    print("             para um orçamento cuja faixa por tarefa varia 5,3×.\n")

    alvo = orcamento.TAREFAS_ALVO
    print(f"categorias, com o orçamento escolhido ({alvo} tarefas)")
    print(f"{'categoria':<26} {'1ª rodada':>10} {'rodadas p/ fechar':>18}")
    for cat, itens in sorted(_ITENS_PRIMEIRA_RODADA.items()):
        rodadas = -(-alvo // itens)          # teto da divisão
        print(f"{cat:<26} {itens:>10} {rodadas:>18}")
    minimo = min(_ITENS_PRIMEIRA_RODADA.values())
    maximo = max(_ITENS_PRIMEIRA_RODADA.values())
    print(f"\n  A primeira rodada produz de {minimo} a {maximo} tarefas — e "
          f"ANTES desta fase\n  ela era o bloco inteiro. Nenhuma das 17 fecha "
          f"{alvo} tarefas em uma rodada,\n  e é por isso que a regra 0a do "
          f"prompt manda continuar com itens novos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

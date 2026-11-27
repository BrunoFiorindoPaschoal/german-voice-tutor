"""Fase 7, bloco 6 — a escolha de cenário de missão.

Reaproveita a MESMA máquina que a S1 já usa para gramática
(`gramatica.cumprivel`/`EXIGENCIA`, Bloco 1.3 / F6.4): um cenário cuja
exigência de classe a agenda do dia não cobre é recusado, com o mesmo aviso
literal que `gramatica.recusas_de_avisos()` já sabe parsear — não há
segunda função de extração, e `gramatica.registrar_recusas()` grava direto
em `topic_recusals` (Bloco 1.3), sem migration nova, exatamente como
`PROPOSTA-MISSAO-TBLT.md` §3.1 previu.

### Por que não existe uma tabela `mission_topics` espelhando `grammar_topics`

`grammar_topics` existe porque o eixo de gramática precisa de intervalo,
`last_outcome`, contagem de reincidência — 17 tópicos com histórico de
sessões. A missão tem 4 a 6 cenários (decisão do Bruno) e nenhuma sessão
rodou ainda: fabricar o mesmo aparato de calibração agora seria medir
antes de existir dado, o oposto do método deste projeto. A rotação usa só
`session_blocks.created_at` — o cenário menos usado recentemente vence,
sem tabela nova.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Cenario:
    id: int
    nome: str
    papel_de: str
    problema_de: str
    milestones_de: list[str]
    foco_categoria: str
    exigencia_classe: str | None
    exigencia_quantidade: int


def _cenarios_ativos(con: sqlite3.Connection) -> list[Cenario]:
    import json

    saida = []
    for r in con.execute(
        """SELECT ms.id, ms.nome, ms.papel_de, ms.problema_de,
                  ms.milestones_de, ms.foco_categoria, ms.exigencia_classe,
                  ms.exigencia_quantidade,
                  (SELECT max(sb.created_at) FROM session_blocks sb
                    WHERE sb.mission_scenario_id = ms.id) AS ultimo_uso
             FROM mission_scenarios ms
            WHERE ms.ativo = 1
            ORDER BY ultimo_uso IS NOT NULL, ultimo_uso, ms.id"""
    ):
        saida.append(Cenario(
            id=r["id"], nome=r["nome"], papel_de=r["papel_de"],
            problema_de=r["problema_de"],
            milestones_de=json.loads(r["milestones_de"]),
            foco_categoria=r["foco_categoria"],
            exigencia_classe=r["exigencia_classe"],
            exigencia_quantidade=r["exigencia_quantidade"]))
    return saida


def cumprivel(cenario: Cenario, classes: dict[str, int] | None) -> bool:
    """Mesmo argumento de `gramatica.cumprivel`: sem agenda, sem recusa."""
    if cenario.exigencia_classe is None or classes is None:
        return True
    return classes.get(cenario.exigencia_classe, 0) >= cenario.exigencia_quantidade


def escolher(con: sqlite3.Connection,
             classes_da_agenda: dict[str, int] | None = None,
             ) -> tuple[Cenario | None, list[str]]:
    """O cenário menos usado recentemente entre os cumpríveis. `(cenario, avisos)`.

    Mesmo padrão literal de aviso que `gramatica.escolher()` usa para a S1 —
    `S1: `{nome}` RECUSADO — ...` — para que `gramatica.recusas_de_avisos()`
    e `registrar_recusas()` sirvam aos dois sem mudança nenhuma.
    """
    cenarios = _cenarios_ativos(con)
    if not cenarios:
        return None, ["MISSAO: nenhum cenário ativo em mission_scenarios."]

    avisos: list[str] = []
    cumpriveis = []
    for c in cenarios:
        if cumprivel(c, classes_da_agenda):
            cumpriveis.append(c)
            continue
        tem = (classes_da_agenda or {}).get(c.exigencia_classe or "", 0)
        avisos.append(
            f"S1: `{c.nome}` RECUSADO — a tarefa dele pede "
            f"{c.exigencia_quantidade} {c.exigencia_classe} e a agenda de "
            f"hoje tem {tem}. O cenário de missão herda a mesma restrição "
            f"da S1 de gramática (Bloco 6): um cenário sem os alvos certos "
            f"na agenda faria a tutora inventar fora da classe pedida.")

    if cumpriveis:
        return cumpriveis[0], avisos

    avisos.append(
        "MISSAO: NENHUM cenário cumprível hoje. O bloco acontece assim "
        "mesmo, com o cenário menos usado — bloco vazio seria pior.")
    return cenarios[0], avisos

"""Fase 5, bloco 2 — os braços do experimento, e a recusa de misturá-los.

### C-F5-1, e de onde ele vem

`tutor latency compare` recusa comparar rodadas com configuração diferente, e
recusou de verdade entre a run 2 e a run 3 (`out_sample_rate` 44 100 → 48 000).
O C-F3-12 valeu contra quem escreveu o código. Este módulo é o mesmo desenho
aplicado ao formato de sessão: **agregar `dois_blocos/v1` com `dois_blocos/v2`
exige ressalva explícita, e sem ela levanta.**

A razão não é simetria estética. É que a v2 desta fase muda o que a sessão FAZ:
fronteira de bloco vira marca (bloco 1), o bloco de gramática ganha orçamento
(bloco 5), nasce um bloco de aquecimento (bloco 6), a legenda ao vivo passa a
existir (bloco 7). A média de v1 e v2 não mede nenhum dos dois.

### O que este módulo NÃO faz

Não decide qual versão é melhor, não plota, e não esconde a sessão excluída: o
braço `declarado_sem_blocos` sai da view com motivo em coluna, e quem o quiser
ignorar ignora por escrito.

### A ressalva de honestidade que atravessa a Fase 5

O braço de tratamento tem **n = 1** — a sessão 9 — e o número dela estava
errado até o bloco 1 desta fase. Depois do conserto ele continua com n = 1.
Nada aqui produz conclusão nova sobre o formato.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

#: Os dois braços que são braços. Os outros valores de `v_experimento.braco`
#: são exclusões, com motivo escrito na própria view.
CONTROLE = "controle"
TRATAMENTO = "tratamento"

#: Exclusões. Não são braço, e não somem: aparecem com `motivo_excluida`.
#:
#: `sandbox` (migration 0060) é de natureza diferente das outras duas. Aquelas
#: descrevem uma sessão do Bruno que deu errado — declarada `dois_blocos` e sem
#: bloco, ou com instrumentação incompleta. Esta descreve uma sessão que **nunca
#: foi dele**: quem falou o alemão do lado do aluno foi o aluno simulado, por texto,
#: sondando as regras do `_METODE` de propósito. Ela é excluída pelo `backend`,
#: que `persist.create_session` escreve a partir de `backend.name` — não por uma
#: flag que alguém precise lembrar de passar.
EXCLUSOES = ("declarado_sem_blocos", "instrumentacao_incompleta", "sandbox")

#: O valor de `sessions.backend` das sessões que são do Bruno. Tudo diferente
#: disto é sandbox, e a migration 0060 é quem faz valer. Mora aqui, e não
#: literal na view e num teste, pelo mesmo motivo de `MARCA_DE`: duas grafias da
#: mesma constante é como um filtro passa a filtrar o que ninguém pediu.
BACKEND_DE_VOZ = "gemini_live"


class VersoesMisturadas(RuntimeError):
    """C-F5-1: agregar formatos de versões diferentes sem ressalva explícita.

    A mensagem carrega **o que mudou** entre as versões, lido de
    `formato_versoes` — dizer só "v1 ≠ v2" transferiria para quem lê o trabalho
    de descobrir se a diferença importa, e é justamente aí que se decide errado.
    """


@dataclass(frozen=True)
class Sessao:
    session_id: int
    formato: str
    versao: int
    braco: str
    n_turnos_bruno: int
    motivo_excluida: str | None
    mudou: str | None
    #: C-F5-2 (bloco 7). A legenda ao vivo muda o que a sessão MEDE — falar
    #: lendo o alemão na tela é leitura assistida —, então ela faz parte da
    #: identidade do formato e não é um adjetivo da sessão.
    #:
    #: **Esta é a condição DECLARADA no início** e continua imutável (trigger
    #: `trg_legenda_e_imutavel`, migration 0033).
    legenda_ao_vivo: bool = False
    #: Bloco 15. O que ACONTECEU durante: `off`, `on` ou `mista`, derivado de
    #: `session_legend_spans`. São duas perguntas diferentes e por isso duas
    #: colunas — o interruptor pode ser virado no meio, e o que foi declarado
    #: no início não pode ser reescrito depois.
    legenda_estado: str = "off"

    @property
    def formato_completo(self) -> str:
        """A identidade da CONDIÇÃO, e é ela que decide o que agrega com o quê.

        O sufixo vem do estado derivado, não do booleano: comparar duas sessões
        exige `formato_versao` igual **e** `legenda_estado` igual. `mista` tem
        sufixo próprio porque não é `on` — uma sessão legendada metade do tempo
        não é comparável nem com uma legendada nem com uma sem legenda, e somar
        as três seria a média de três condições diferentes.

        `formato_versao` **não** sobe com isto: ela é literal por nome de
        formato e a legenda é dimensão ortogonal — ver o topo da migration 0046.
        """
        sufixo = {"on": "+legenda", "mista": "+legenda_mista"}.get(
            self.legenda_estado, "")
        return f"{self.formato}/v{self.versao}{sufixo}"


def sessoes(con: sqlite3.Connection, braco: str | None = None) -> list[Sessao]:
    """Uma linha por sessão, com braço e versão. Lê `v_experimento`."""
    sql = "SELECT * FROM v_experimento"
    args: tuple = ()
    if braco is not None:
        sql += " WHERE braco = ?"
        args = (braco,)
    return [
        Sessao(session_id=r["session_id"], formato=r["formato"],
               versao=r["formato_versao"], braco=r["braco"],
               n_turnos_bruno=r["n_turnos_bruno"],
               motivo_excluida=r["motivo_excluida"], mudou=r["mudou"],
               legenda_ao_vivo=bool(r["legenda_ao_vivo"]),
               legenda_estado=r["legenda_estado"])
        for r in con.execute(sql + " ORDER BY session_id", args)
    ]


def versoes_em(sessoes_: list[Sessao]) -> set[str]:
    return {s.formato_completo for s in sessoes_}


def exigir_versao_unica(con: sqlite3.Connection, sessoes_: list[Sessao],
                        *, ressalva: bool = False) -> set[str]:
    """Levanta se houver mais de uma versão e `ressalva` for falso.

    Devolve o conjunto de versões, para que o chamador que passou `ressalva=True`
    possa imprimi-lo — ressalva que não aparece na tela não é ressalva.
    """
    vs = versoes_em(sessoes_)
    if len(vs) <= 1 or ressalva:
        return vs
    mudancas = {
        f"{r['formato']}/v{r['versao']}": r["mudou"]
        for r in con.execute("SELECT formato, versao, mudou FROM formato_versoes")
    }
    detalhe = "\n".join(
        f"  - {v}: {mudancas.get(v, '(sem changelog — isto é um bug)')}"
        for v in sorted(vs))
    raise VersoesMisturadas(
        f"agregar {len(vs)} versões de formato numa média só: {sorted(vs)}.\n"
        f"O que muda entre elas:\n{detalhe}\n"
        f"Se a agregação for mesmo o que você quer, peça-a com a ressalva "
        f"explícita — e ela vai aparecer ao lado do número.")


def agregar(con: sqlite3.Connection, braco: str,
            *, ressalva: bool = False) -> tuple[list[Sessao], set[str]]:
    """As sessões de um braço, e as versões que elas cobrem.

    Recusa versões misturadas por default. É o mesmo contrato de
    `tutor latency compare`, e vale contra quem escreveu o código também.
    """
    ss = sessoes(con, braco)
    return ss, exigir_versao_unica(con, ss, ressalva=ressalva)

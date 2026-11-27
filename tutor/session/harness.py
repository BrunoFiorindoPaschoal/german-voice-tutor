"""Harness de contra-regressão — F3.2. As medidas que impedem a Fase 3 de ser teatro.

O critério de saída desta fase é um número contínuo (latência) que se melhora
piorando o produto: basta a tutora falar menos, ou cortar o começo da fala dela,
e o número desce. O C-F3-5 existe contra isso — nenhuma otimização é aceita sem
estas medidas antes e depois, lado a lado.

São três, e as três estão medidas:

1. `verbosidade`  — quantas palavras a tutora diz por fala. Vem do banco.
2. `inteligibilidade` — a saída sai limpa no caminho real?   Vem do loopback.
3. `perda_de_silaba` — quanto do começo se perde sem o mixer. Idem.

As duas últimas moram em `tutor.session.loopback` porque precisam de hardware:
tocam um sinal conhecido pelo caminho real e o capturam de volta no endpoint.
Ficaram marcadas `BLOQUEADA` de 2026-08-06 até eu descobrir que o `soundcard`
expõe o loopback de WASAPI que o `sounddevice` não expõe — a história e as duas
armadilhas de ordem estão no docstring daquele módulo.

Por isso são dois comandos e não um: `harness run` lê o banco e roda em
qualquer lugar, `harness audio` precisa do fone ligado e faz barulho.

## Por que a unidade é a «fala» e não a linha de `session_turns`

Medido em 2026-08-06: a sessão 5 grava um turno da tutora por fragmento de
texto (`'Hast du eigentlich'`, `' schon mal'`, `' was an'` — 92 linhas), e a
sessão 6 grava o turno inteiro numa linha só (13 linhas, 204 a 343 caracteres).
Palavras por linha compara 92 fragmentos contra 13 parágrafos e não significa
nada.

A «fala» — sequência contígua de linhas da tutora sem uma linha do usuário no
meio — é estável nos dois formatos, e é também o que o Bruno experimenta:
quanto ela falou antes de ele poder falar de novo. É essa que responde
«a otimização deixou a tutora mais lacônica?».
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tutor.session.latency import _quantil

MEDIDAS_DE_AUDIO = (
    (
        "inteligibilidade",
        "a saída sai limpa no caminho real? Existe porque o WASAPI na saída "
        "saía distorcido a ponto de não se entender e o PortAudio NÃO avisa — "
        "`is_format_supported` devolve True e o `open()` não levanta.",
    ),
    (
        "perda_de_silaba",
        "quanto do começo da fala se perde depois de um vão de silêncio, com "
        "e sem o `KeepAliveMixer`. É um PISO: o loopback fica antes do A2DP e "
        "o C-F3-8 continua exigindo um tap acústico para se dar por satisfeito.",
    ),
)


@dataclass(frozen=True)
class Verbosidade:
    """Palavras por fala da tutora. n é o número de falas, não de linhas."""

    session_id: int
    n: int
    linhas: int
    total_palavras: int
    mediana: float | None
    p90: float | None
    minimo: int | None
    maximo: int | None
    agregado: bool


def falas_da_tutora(con: sqlite3.Connection, session_id: int) -> list[str]:
    """Linhas contíguas da tutora coladas numa fala só.

    A cola é `""`, não `" "`: no formato fragmentado o espaço já vem dentro do
    fragmento (`' schon mal'`), e acrescentar outro criaria palavra vazia na
    contagem. No formato agregado não há o que colar.
    """
    falas: list[str] = []
    atual: list[str] = []
    for row in con.execute(
        "SELECT speaker, text_live FROM session_turns "
        "WHERE session_id = ? ORDER BY idx",
        (session_id,),
    ):
        if row["speaker"] == "tutor":
            atual.append(row["text_live"])
        elif atual:
            falas.append("".join(atual))
            atual = []
    if atual:
        falas.append("".join(atual))
    return falas


def _palavras(texto: str) -> int:
    return len(texto.split())


def verbosidade(con: sqlite3.Connection, session_id: int) -> Verbosidade:
    falas = falas_da_tutora(con, session_id)
    linhas = con.execute(
        "SELECT COUNT(*) FROM session_turns "
        "WHERE session_id = ? AND speaker = 'tutor'",
        (session_id,),
    ).fetchone()[0]
    contagens = [_palavras(f) for f in falas]
    return Verbosidade(
        session_id=session_id,
        n=len(contagens),
        linhas=linhas,
        total_palavras=sum(contagens),
        mediana=_quantil(sorted(contagens), 0.5) if contagens else None,
        p90=_quantil(sorted(contagens), 0.9) if contagens else None,
        minimo=min(contagens) if contagens else None,
        maximo=max(contagens) if contagens else None,
        # Uma linha por fala significa que a sessão já grava o turno agregado.
        agregado=bool(falas) and linhas <= len(falas),
    )



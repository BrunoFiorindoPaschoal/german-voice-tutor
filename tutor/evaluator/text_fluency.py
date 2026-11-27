"""F2.0.c — as duas métricas de fluência que saem do TEXTO, não do VAD.

`self_correction_count` e `filler_ratio` ficaram NULL a Fase 1 inteira, e o
motivo estava escrito em `session/fluency.py`: nenhum dos dois é métrica de
timing. Eles saem do `transcript_verbatim` do avaliador batch — o único texto do
projeto obrigado a preservar hesitação e autocorreção (I-1). O transcript da
Live não serve: normaliza, e D-2 o proíbe como insumo de veredito.

### Autocorreção: contada, não detectada

`self_corrections` já está no contrato (`contract.py:113`) e é o próprio
avaliador que decide o que é autocorreção, com o verbatim na mão. Este módulo
**soma**; ele não procura. Escrever aqui um regex para "ähm… nein, ich meine"
seria heurística sem taxa de erro medida, e o precedente do projeto é validação
de lema 0/8 e gênero por composto 9%.

### Filler: lista FECHADA de não-palavras

Aqui há uma decisão que precisa ficar explícita, porque C-9 vale. `FILLERS` é
uma lista fechada de tokens que **não são palavras do alemão**: `äh`, `ähm`,
`ehm`, `öh`, `hm`, `mhm` e variantes de grafia do ASR. Não é heurística
semântica — é pertencimento a um conjunto, e o erro possível é o ASR grafar a
hesitação de um jeito que não está na lista (falso negativo), nunca contar
palavra real como hesitação.

Ficam **deliberadamente de fora** `also`, `ja`, `halt`, `eben`, `eh` e `naja`.
Todas são palavras de verdade, e três delas são Modalpartikeln — que o §7 trata
como **achado positivo** para C1, não como ruído. Contá-las como filler
penalizaria exatamente o que o projeto quer que apareça.

`filler_ratio` é gravado com numerador e denominador ao lado (migration 0008):
ratio sozinho não se audita.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field

from tutor.state.db import now

#: Mesma definição de palavra do `session/fluency.py`. Contar palavra não é
#: análise linguística.
_PALAVRA = re.compile(r"[^\W\d_]+", re.UNICODE)

#: Lista FECHADA. Ver o cabeçalho para o que está fora e por quê.
FILLERS: frozenset[str] = frozenset({
    "äh", "ähh", "ähhh", "ähm", "ähmm", "ähem",
    "ah", "ahm", "ehm", "em",
    "öh", "öhm",
    "hm", "hmm", "hmmm", "mh", "mhm", "mmh",
})


@dataclass(frozen=True)
class FluenciaDeTexto:
    self_correction_count: int
    filler_count: int
    verbatim_words: int
    filler_ratio: float | None
    n_avaliacoes: int
    #: Quais tokens de fato casaram, com contagem. É o que torna a lista fechada
    #: verificável a olho contra o dado real em vez de aceita na palavra.
    por_token: dict[str, int] = field(default_factory=dict)


def computar(con: sqlite3.Connection, session_id: int) -> FluenciaDeTexto:
    """Lê o verbatim das avaliações VÁLIDAS da sessão e conta.

    Só das válidas, mesma regra de `production._evidencias`: uma avaliação com
    `valid=0` não tem veredito, e usar o JSON dela seria usar exatamente o que o
    contrato recusou.
    """
    autocorrecoes = 0
    palavras = 0
    tokens: Counter[str] = Counter()
    n = 0

    for r in con.execute(
        "SELECT raw_json FROM evaluations WHERE session_id=? AND valid=1",
        (session_id,)
    ):
        try:
            dados = json.loads(r["raw_json"])
        except (json.JSONDecodeError, TypeError):
            continue
        verbatim = dados.get("transcript_verbatim") or ""
        if not verbatim.strip():
            continue
        n += 1
        autocorrecoes += len(dados.get("self_corrections") or [])
        for t in _PALAVRA.findall(verbatim):
            palavras += 1
            chave = t.casefold()
            if chave in FILLERS:
                tokens[chave] += 1

    fillers = sum(tokens.values())
    return FluenciaDeTexto(
        self_correction_count=autocorrecoes,
        filler_count=fillers,
        verbatim_words=palavras,
        # NULL, não zero, quando não há verbatim nenhum: zero diria "medi e não
        # achou", NULL diz "não tenho de onde medir". Mesma disciplina do F1.4.
        filler_ratio=(fillers / palavras) if palavras else None,
        n_avaliacoes=n,
        por_token=dict(tokens.most_common()),
    )


def salvar(con: sqlite3.Connection, session_id: int, f: FluenciaDeTexto) -> None:
    """UPDATE, nunca INSERT: a linha é do F1.4 e as métricas de timing são dele.

    Se a linha não existir, não se cria uma aqui — uma `fluency_metrics` sem as
    métricas do VAD seria uma linha que parece calculada e não é.
    """
    with con:
        con.execute(
            """UPDATE fluency_metrics
                  SET self_correction_count=?, filler_ratio=?, filler_count=?,
                      verbatim_words=?, text_metrics_from='evaluator_verbatim',
                      text_metrics_at=?
                WHERE session_id=?""",
            (f.self_correction_count, f.filler_ratio, f.filler_count,
             f.verbatim_words, now(), session_id),
        )


def atualizar(con: sqlite3.Connection, session_id: int) -> FluenciaDeTexto:
    f = computar(con, session_id)
    salvar(con, session_id, f)
    return f
